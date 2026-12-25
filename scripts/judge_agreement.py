"""How far two judges agree on the same claims (no API call, free).

Takes pairs of claims reports from regrade_claims.py where the second was made with
--claims-from the first, so both judges classified the very same claims. For every
answer model and in total it reports
- the confusion table of verdicts (first judge in rows, second in columns);
- raw agreement, Cohen's kappa and Gwet's AC1 over the three verdicts. Kappa drops when
  one verdict is far more common than the others (most claims are correct), and AC1 does
  not, so both are shown;
- 95% intervals from a question-level bootstrap (claims of one answer stay together);
- the share of claims one judge called correct and the other wrong (the disagreements
  that matter most for the correct rate).

    python scripts\\judge_agreement.py FIRST_A.json SECOND_A.json FIRST_B.json SECOND_B.json ...
"""

import argparse
import random
from datetime import date
from pathlib import Path

import json

from legal_agentic_rag.eval.runs import report_path, write_report

REPO = Path(__file__).resolve().parents[1]
VERDICTS = ("correct", "wrong", "unverifiable")


def aligned(first: dict, second: dict) -> list[list[tuple[str, str, str]]]:
    """Per answer (question x system), the (system, first verdict, second verdict) of each claim."""
    second_cases = {c["id"]: c for c in second["cases"]}
    groups = []
    for case in first["cases"]:
        other = second_cases[case["id"]]
        for system, graded in case["systems"].items():
            claims, again = graded["claims"], other["systems"][system]["claims"]
            if not claims or not again:
                continue
            if [c["claim"] for c in claims] != [c["claim"] for c in again]:
                raise ValueError(f"{case['id']} {system}: the two reports graded different claims")
            groups.append([(system, a["verdict"], b["verdict"]) for a, b in zip(claims, again)])
    return groups


def agreement(rows: list[tuple[str, str, str]]) -> dict:
    n = len(rows)
    table = {a: {b: sum(1 for _, x, y in rows if x == a and y == b) for b in VERDICTS} for a in VERDICTS}
    observed = sum(table[v][v] for v in VERDICTS) / n
    first = {v: sum(table[v].values()) / n for v in VERDICTS}
    second = {v: sum(table[a][v] for a in VERDICTS) / n for v in VERDICTS}
    chance_kappa = sum(first[v] * second[v] for v in VERDICTS)
    mean = {v: (first[v] + second[v]) / 2 for v in VERDICTS}
    chance_ac1 = sum(m * (1 - m) for m in mean.values()) / (len(VERDICTS) - 1)
    kappa = (observed - chance_kappa) / (1 - chance_kappa) if chance_kappa < 1 else 1.0
    ac1 = (observed - chance_ac1) / (1 - chance_ac1)
    return {
        "claims": n,
        "agreement": observed,
        "kappa": kappa,
        "ac1": ac1,
        "correct_vs_wrong": (table["correct"]["wrong"] + table["wrong"]["correct"]) / n,
        "table": table,
    }


def summarize(groups: list[list[tuple]], bootstraps: int, seed: int) -> dict:
    rows = [r for g in groups for r in g]
    result = agreement(rows)
    rng = random.Random(seed)
    draws = []
    for _ in range(bootstraps):
        sample = [r for g in rng.choices(groups, k=len(groups)) for r in g]
        draws.append(agreement(sample))
    for key in ("agreement", "kappa", "ac1", "correct_vs_wrong"):
        values = sorted(d[key] for d in draws)
        result[key] = round(result[key], 4)
        result[f"{key}_ci95"] = [round(values[int(0.025 * bootstraps)], 4), round(values[int(0.975 * bootstraps) - 1], 4)]
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("reports", nargs="+", help="first, second, first, second, ...: each second made with --claims-from its first")
    parser.add_argument("--bootstraps", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=20261126)
    parser.add_argument("--output", help="Default: data/eval/reports/judge_agreement_<time>.json")
    args = parser.parse_args()

    models, everything = [], []
    if len(args.reports) % 2:
        raise SystemExit("Give the reports in pairs: first, second, first, second, ...")
    for first_path, second_path in zip(args.reports[::2], args.reports[1::2]):
        first = json.loads(Path(first_path).read_text(encoding="utf-8"))
        second = json.loads(Path(second_path).read_text(encoding="utf-8"))
        groups = aligned(first, second)
        everything += groups
        models.append(
            {
                "answer_model": first["answer_model"],
                "judges": [first["judge_model"], second["judge_model"]],
                "first": Path(first_path).as_posix(),
                "second": Path(second_path).as_posix(),
                "all": summarize(groups, args.bootstraps, args.seed),
                "by_system": {
                    system: summarize([g for g in groups if g[0][0] == system], args.bootstraps, args.seed) for system in ("ours", "alone")
                },
            }
        )
    report = {
        "evaluation": "agreement of two judges on the same claims",
        "as_of": date.today().isoformat(),
        "method": f"Cohen's kappa and Gwet's AC1 over {', '.join(VERDICTS)}; question-level bootstrap, {args.bootstraps} draws, seed {args.seed}",
        "models": models,
        "total": summarize(everything, args.bootstraps, args.seed),
    }
    out = Path(args.output) if args.output else report_path(REPO / "data/eval/reports", "judge_agreement")
    show = {m["answer_model"]: {k: v for k, v in m["all"].items() if k != "table"} for m in models}
    write_report(report, out, show=show | {"total": {k: v for k, v in report["total"].items() if k != "table"}})
    print(f"-> {out}")


if __name__ == "__main__":
    main()
