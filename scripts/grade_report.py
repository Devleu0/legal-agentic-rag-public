"""How well the trust score tracks graded answers: join a trust report made with
`scripts/evaluate_trust.py --rewrite --verify --answer` and the compare report that graded
it (`scripts/compare_baselines.py --judge-model gpt-4o`). No model is called.

Prints, for answered everyday questions (not article lookups, unanswerable or ambiguous
ones): the graders' verdicts, the share correct with no false point of law, the AUC of the
score for a correct answer, and the accuracy at higher thresholds (ROADMAP 1.4, T-9).

    python scripts\\grade_report.py <trust report> <compare report>
"""

import argparse
import json
from pathlib import Path


def auc(positives: list[float], negatives: list[float]) -> float | None:
    if not positives or not negatives:
        return None
    wins = sum((p > n) + 0.5 * (p == n) for p in positives for n in negatives)
    return round(wins / (len(positives) * len(negatives)), 3)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trust")
    parser.add_argument("compare")
    args = parser.parse_args()
    trust = {case["id"]: case for case in json.loads(Path(args.trust).read_text(encoding="utf-8"))["cases"]}
    rows = []
    for case in json.loads(Path(args.compare).read_text(encoding="utf-8"))["cases"]:
        scored = trust.get(case["id"])
        judgment = case["ours"].get("judgment")
        if not scored or case["category"] in ("article_lookup", "unanswerable") or scored.get("ambiguous"):
            continue
        if not isinstance(judgment, dict) or case["ours"].get("abstained"):
            continue
        correct = judgment.get("verdict") == "correct" and not judgment.get("false_claim")
        rows.append((scored["score"], correct, judgment.get("verdict"), bool(judgment.get("false_claim")), scored["found"]))
    if not rows:
        raise SystemExit("No graded answers to compare")
    n = len(rows)
    print(f"answered and graded: {n}")
    print("verdicts:", {v: sum(r[2] == v for r in rows) for v in ("correct", "partial", "wrong")})
    print(f"correct with no false claim: {sum(r[1] for r in rows)} ({sum(r[1] for r in rows) / n:.0%})")
    print(f"false point of law: {sum(r[3] for r in rows)} ({sum(r[3] for r in rows) / n:.0%})")
    print("AUC, score for a correct answer:", auc([r[0] for r in rows if r[1]], [r[0] for r in rows if not r[1]]))
    print("AUC, score for no false claim:", auc([r[0] for r in rows if not r[3]], [r[0] for r in rows if r[3]]))
    found = [r for r in rows if r[4]]
    print(f"expected source found: {len(found)} answered, {sum(r[1] for r in found)} correct;"
          f" missed: {n - len(found)} answered, {sum(r[1] for r in rows if not r[4])} correct")
    for cut in (0.45, 0.6, 0.7, 0.8):
        selected = [r for r in rows if r[0] >= cut]
        if selected:
            print(f"score >= {cut}: {len(selected)} answered, {sum(r[1] for r in selected) / len(selected):.0%} correct,"
                  f" {sum(r[3] for r in selected) / len(selected):.0%} with a false claim")


if __name__ == "__main__":
    main()
