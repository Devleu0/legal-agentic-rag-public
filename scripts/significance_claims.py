"""Test whether ours beats the same model alone in claim-graded reports (regrade_claims.py),
reading the reports only (no API call, free).

The question is the unit: both answers to one question are a pair, and the claims inside
an answer are not independent (the reports' own caveat), so nothing is tested claim by
claim. Pairs are the questions both systems answered (ours withholds some).

Primary measures, per model (models x 2 tests, Holm-corrected together):
- correct rate: correct claims / claims, pooled over the paired questions;
- wrong claims per answer.
Each difference (ours - alone) gets
- a paired permutation test: within each question the two answers' labels are swapped
  at random (a sign flip), two-sided, p = (hits + 1) / (permutations + 1), with its Monte
  Carlo standard error;
- a 95% interval from a question-level (cluster) bootstrap, percentile method.
Secondary, not corrected: whether an answer has any wrong claim (exact McNemar), the
correct rate leaving unverifiable claims out, the mean of per-question correct rates (each
answer weighs the same, whatever its number of claims), and every measure split by where
the question came from (H2-KL consultation cases, H2-AI).

With more than one report (2026-11-26, D-67):
- pooled: the mean over models of each model's difference, one test across models (the
  sign flips stay within each model's pairs; the bootstrap draws questions once for all
  models, since the models answered the same questions);
- heterogeneity: bootstrap intervals for the difference between two models' effects;
- withheld questions: the questions ours withheld but alone answered are put back in two
  ways, with ours given alone's own counts (no effect there) and with ours given k wrong
  claims and nothing else, raising k until the result is no longer significant (tipping
  point);
- power: how many questions a two-sided 0.05 test with 80% power would need for the
  effect seen, from the per-question spread (normal approximation).

    python scripts\\significance_claims.py data\\eval\\reports\\claims_A.json data\\eval\\reports\\claims_B.json ...
    python scripts\\significance_claims.py --ids-from 81 ...    # only heldout_v2 questions 81-100 (by position in the report)
"""

import argparse
import json
import math
import random
import statistics
from datetime import date
from pathlib import Path

from legal_agentic_rag.eval.runs import report_path, write_report

REPO = Path(__file__).resolve().parents[1]
SOURCES = {"H2-KL": "공단 사례", "H2-AI": "AI 질문"}
PRIMARY = ("correct_rate", "wrong_per_answer")
Z_TWO_SIDED_05, Z_POWER_80 = 1.959964, 0.841621


def counts(system: dict) -> dict | None:
    """Claim counts of one answer, or None when it was withheld or not graded."""
    if system["withheld"] or system["claims"] is None:
        return None
    verdicts = [c["verdict"] for c in system["claims"]]
    return {v: verdicts.count(v) for v in ("correct", "wrong", "unverifiable")} | {"claims": len(verdicts)}


def pairs(report: dict) -> list[dict]:
    """One row per question both systems answered: {"id", "ours", "alone"}."""
    rows = []
    for case in report["cases"]:
        ours, alone = counts(case["systems"]["ours"]), counts(case["systems"]["alone"])
        if ours is not None and alone is not None:
            rows.append({"id": case["id"], "ours": ours, "alone": alone})
    return rows


def withheld_by_ours(report: dict) -> list[dict]:
    """The questions ours withheld and alone answered: {"id", "alone"}."""
    rows = []
    for case in report["cases"]:
        ours, alone = counts(case["systems"]["ours"]), counts(case["systems"]["alone"])
        if ours is None and alone is not None:
            rows.append({"id": case["id"], "alone": alone})
    return rows


def ratio(rows: list[dict], side: str, top: tuple, bottom: tuple) -> float:
    num = sum(r[side][k] for r in rows for k in top)
    den = sum(r[side][k] for r in rows for k in bottom)
    return num / den if den else float("nan")


def mean_rate(rows: list[dict], side: str) -> float:
    rates = [r[side]["correct"] / r[side]["claims"] for r in rows if r[side]["claims"]]
    return sum(rates) / len(rates) if rates else float("nan")


MEASURES = {
    "correct_rate": lambda rows, side: ratio(rows, side, ("correct",), ("claims",)),
    "wrong_per_answer": lambda rows, side: sum(r[side]["wrong"] for r in rows) / len(rows),
    "correct_rate_without_unverifiable": lambda rows, side: ratio(rows, side, ("correct",), ("correct", "wrong")),
    "mean_question_correct_rate": mean_rate,
}


def difference(measure, rows: list[dict]) -> float:
    return measure(rows, "ours") - measure(rows, "alone")


def flip(rows: list[dict], rng: random.Random) -> list[dict]:
    return [r if rng.random() < 0.5 else {"id": r["id"], "ours": r["alone"], "alone": r["ours"]} for r in rows]


def permutation_p(measure, rows: list[dict], n: int, rng: random.Random) -> float:
    observed = abs(difference(measure, rows))
    # The tolerance keeps a permutation equal to the observed one from missing by rounding.
    hits = sum(abs(difference(measure, flip(rows, rng))) >= observed - 1e-12 for _ in range(n))
    return (hits + 1) / (n + 1)


def monte_carlo_se(p: float, n: int) -> float:
    return math.sqrt(p * (1 - p) / n)


def percentile_ci(values: list[float]) -> list[float]:
    values = sorted(v for v in values if not math.isnan(v))
    return [values[int(0.025 * len(values))], values[int(0.975 * len(values)) - 1]]


def bootstrap_ci(measure, rows: list[dict], n: int, rng: random.Random) -> list[float]:
    return percentile_ci([difference(measure, rng.choices(rows, k=len(rows))) for _ in range(n)])


def bootstrap_se(measure, rows: list[dict], n: int, rng: random.Random) -> float:
    values = [difference(measure, rng.choices(rows, k=len(rows))) for _ in range(n)]
    return statistics.stdev(v for v in values if not math.isnan(v))


def mcnemar_exact(rows: list[dict]) -> dict:
    """Answers with any wrong claim: questions where only ours has one (b) against
    questions where only alone has one (c), exact two-sided binomial test."""
    b = sum(r["ours"]["wrong"] > 0 and r["alone"]["wrong"] == 0 for r in rows)
    c = sum(r["ours"]["wrong"] == 0 and r["alone"]["wrong"] > 0 for r in rows)
    k, m = min(b, c), b + c
    p = min(1.0, 2 * sum(math.comb(m, i) for i in range(k + 1)) / 2**m) if m else 1.0
    return {"only_ours_wrong": b, "only_alone_wrong": c, "p": p}


def holm(pvalues: dict) -> dict:
    """Holm-Bonferroni adjusted p-values, same keys."""
    order = sorted(pvalues, key=pvalues.get)
    adjusted, running = {}, 0.0
    for i, key in enumerate(order):
        running = max(running, min(1.0, (len(order) - i) * pvalues[key]))
        adjusted[key] = running
    return adjusted


def describe(measure, rows: list[dict], permutations: int, bootstraps: int, seed: int) -> dict:
    p = permutation_p(measure, rows, permutations, random.Random(seed + 1))
    return {
        "ours": round(measure(rows, "ours"), 4),
        "alone": round(measure(rows, "alone"), 4),
        "difference": round(difference(measure, rows), 4),
        "ci95": [round(v, 4) for v in bootstrap_ci(measure, rows, bootstraps, random.Random(seed))],
        "p": p,
        "p_mc_se": round(monte_carlo_se(p, permutations), 6),
    }


def questions_needed(measure, rows: list[dict], bootstraps: int, seed: int) -> int | None:
    """Questions a two-sided 0.05 test with 80% power needs for the observed difference,
    scaling the bootstrap standard error by the square root of the question count."""
    effect = abs(difference(measure, rows))
    if not effect:
        return None
    se = bootstrap_se(measure, rows, bootstraps, random.Random(seed + 2))
    return math.ceil(len(rows) * ((Z_TWO_SIDED_05 + Z_POWER_80) * se / effect) ** 2)


def power_at(measure, rows: list[dict], n: int, bootstraps: int, seed: int) -> float:
    """Normal-approximation power of a two-sided 0.05 test at n questions."""
    se = bootstrap_se(measure, rows, bootstraps, random.Random(seed + 2)) * math.sqrt(len(rows) / n)
    z = abs(difference(measure, rows)) / se
    return 0.5 * math.erfc(-(z - Z_TWO_SIDED_05) / math.sqrt(2))


def withheld_sensitivity(report: dict, rows: list[dict], permutations: int, seed: int, max_k: int = 10) -> dict:
    """Put back the questions ours withheld (alone answered): with ours = alone's counts,
    and with ours = k wrong claims, k = 0..max_k, until p >= 0.05 or the sign turns."""
    gone = withheld_by_ours(report)
    result = {"withheld_questions": len(gone)}
    if not gone:
        return result
    same = rows + [{"id": g["id"], "ours": g["alone"], "alone": g["alone"]} for g in gone]
    result["ours_as_alone"] = {
        name: {"difference": round(difference(MEASURES[name], same), 4), "p": permutation_p(MEASURES[name], same, permutations, random.Random(seed + 3))}
        for name in PRIMARY
    }
    tipping = {}
    for name in PRIMARY:
        tipping[name] = None
        for k in range(max_k + 1):
            bad = {"correct": 0, "wrong": k, "unverifiable": 0, "claims": k}
            filled = rows + [{"id": g["id"], "ours": bad, "alone": g["alone"]} for g in gone]
            diff = difference(MEASURES[name], filled)
            helps = diff > 0 if name == "correct_rate" else diff < 0
            p = permutation_p(MEASURES[name], filled, permutations, random.Random(seed + 4))
            if not helps or p >= 0.05:
                tipping[name] = {"k": k, "difference": round(diff, 4), "p": p}
                break
    result["tipping_point"] = tipping
    return result


def analyse(report: dict, permutations: int, bootstraps: int, seed: int) -> dict:
    rows = pairs(report)
    result = {
        "answer_model": report["answer_model"],
        "judge_model": report.get("judge_model"),
        "questions": len(report["cases"]),
        "paired": len(rows),
        "measures": {name: describe(m, rows, permutations, bootstraps, seed) for name, m in MEASURES.items()},
        "any_wrong_mcnemar": mcnemar_exact(rows),
        "questions_for_80pct_power": {name: questions_needed(MEASURES[name], rows, bootstraps, seed) for name in PRIMARY},
        "withheld": withheld_sensitivity(report, rows, max(1000, permutations // 4), seed),
        "by_source": {},
    }
    for prefix, label in SOURCES.items():
        part = [r for r in rows if r["id"].startswith(prefix)]
        if part:
            result["by_source"][label] = {"paired": len(part)} | {
                name: describe(m, part, permutations, bootstraps, seed) for name, m in MEASURES.items()
            }
    return result


def pooled_difference(measure, by_model: list[list[dict]]) -> float:
    return sum(difference(measure, rows) for rows in by_model) / len(by_model)


def joint_draw(by_model: list[list[dict]], rng: random.Random) -> list[list[dict]]:
    """One bootstrap draw of questions, shared by every model."""
    index = [{r["id"]: r for r in rows} for rows in by_model]
    ids = sorted(set().union(*index))
    drawn = rng.choices(ids, k=len(ids))
    return [[rows[i] for i in drawn if i in rows] for rows in index]


def pooled(by_model: list[list[dict]], names: list[str], permutations: int, bootstraps: int, seed: int) -> dict:
    result = {}
    for name in PRIMARY:
        measure = MEASURES[name]
        observed = pooled_difference(measure, by_model)
        rng = random.Random(seed + 5)
        hits = sum(
            abs(pooled_difference(measure, [flip(rows, rng) for rows in by_model])) >= abs(observed) - 1e-12 for _ in range(permutations)
        )
        p = (hits + 1) / (permutations + 1)
        rng = random.Random(seed + 6)
        draws = [joint_draw(by_model, rng) for _ in range(bootstraps)]
        effects = [[difference(measure, rows) for rows in draw] for draw in draws]
        heterogeneity = {
            f"{names[a]} - {names[b]}": {
                "difference": round(difference(measure, by_model[a]) - difference(measure, by_model[b]), 4),
                "ci95": [round(v, 4) for v in percentile_ci([e[a] - e[b] for e in effects])],
            }
            for a in range(len(names))
            for b in range(a + 1, len(names))
        }
        result[name] = {
            "difference": round(observed, 4),
            "ci95": [round(v, 4) for v in percentile_ci([sum(e) / len(e) for e in effects])],
            "p": p,
            "p_mc_se": round(monte_carlo_se(p, permutations), 6),
            "heterogeneity": heterogeneity,
        }
    return result


def keep_from(report: dict, start: int) -> dict:
    """The report with only its cases from position `start` (1-based) on."""
    return report | {"cases": report["cases"][start - 1 :]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("claims", nargs="+", help="claims_<model>_<time>.json reports from regrade_claims.py")
    parser.add_argument("--permutations", type=int, default=20000)
    parser.add_argument("--bootstraps", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=20261126)
    parser.add_argument("--ids-from", type=int, default=1, help="Use only the cases from this position on (1-based).")
    parser.add_argument("--output", help="Default: data/eval/reports/significance_<time>.json")
    args = parser.parse_args()

    reports = [keep_from(json.loads(Path(path).read_text(encoding="utf-8")), args.ids_from) for path in args.claims]
    models = [
        {"claims_report": Path(path).as_posix()} | analyse(report, args.permutations, args.bootstraps, args.seed)
        for path, report in zip(args.claims, reports)
    ]
    primary = {(i, name): m["measures"][name]["p"] for i, m in enumerate(models) for name in PRIMARY}
    for (i, name), p in holm(primary).items():
        models[i]["measures"][name]["p_holm"] = p

    report = {
        "evaluation": "paired significance of ours against the same model alone, question as the unit",
        "as_of": date.today().isoformat(),
        "method": {
            "unit": "question; pairs are the questions both systems answered",
            "cases_from": args.ids_from,
            "primary": "correct_rate and wrong_per_answer for every model, Holm-corrected together",
            "test": f"paired permutation (label swap within a question), {args.permutations} draws, two-sided",
            "interval": f"question-level bootstrap, {args.bootstraps} draws, 95% percentile",
            "secondary": "any_wrong_mcnemar, correct_rate_without_unverifiable, mean_question_correct_rate, by_source, "
            "pooled, heterogeneity, withheld sensitivity, power; not corrected",
            "seed": args.seed,
        },
        "caveats": [
            "The tests cover sampling over questions only: judge error is checked apart (judge agreement), not inside the intervals.",
            "One run per system: run-to-run variation of the answering models is not in the intervals.",
            "Questions ours withheld are left out of the pairs; the withheld section shows how far that could move the result.",
        ],
        "models": models,
    }
    if len(reports) > 1:
        names = [m["answer_model"] for m in models]
        report["pooled"] = pooled([pairs(r) for r in reports], names, args.permutations, args.bootstraps, args.seed)
    out = Path(args.output) if args.output else report_path(REPO / "data/eval/reports", "significance")
    show = {
        m["answer_model"]: {name: {k: v[k] for k in ("difference", "ci95", "p", "p_holm") if k in v} for name, v in m["measures"].items()}
        | {"paired": m["paired"], "power_n": m["questions_for_80pct_power"], "withheld": m["withheld"]}
        for m in models
    } | ({"pooled": report["pooled"]} if "pooled" in report else {})
    write_report(report, out, show=show)
    print(f"-> {out}")


if __name__ == "__main__":
    main()
