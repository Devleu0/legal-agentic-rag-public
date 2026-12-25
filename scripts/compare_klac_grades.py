"""Compare KLAC grade files (grade_klac.py / grade_klac_standalone.py output) on the
questions every file has: answered, withheld, average, distribution, and a per-question
head-to-head where both answered.

    python scripts\\compare_klac_grades.py ours=...ours.jsonl sonnet=...sonnet.jsonl [--ids ids.txt]
"""

import argparse
import sys
from collections import defaultdict
from pathlib import Path

from legal_agentic_rag.eval.runs import read_jsonl


def load(path: str) -> dict[str, dict]:
    # The last grade of a question wins.
    return {row["question_id"]: row for row in read_jsonl(path)}


def stats(rows: list[dict]) -> dict:
    scored = [r["score"] for r in rows if r["score"] is not None]
    return {
        "n": len(rows),
        "answered": len(scored),
        "withheld": sum(r["note"] == "보류" for r in rows),
        "error": sum(r["note"] == "오류" for r in rows),
        "mean": sum(scored) / len(scored) if scored else float("nan"),
        "ge4": sum(s >= 4 for s in scored),
        "one": sum(s == 1 for s in scored),
        "dist": [sum(s == k for s in scored) for k in range(1, 7)],
        "usd": sum(r.get("question_cost_usd", 0.0) for r in rows),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", help="name=path")
    parser.add_argument("--ids", help="Limit to these ids (one per line).")
    args = parser.parse_args()
    systems = {name: load(path) for name, path in (item.split("=", 1) for item in args.files)}
    common = set.intersection(*(set(rows) for rows in systems.values()))
    if args.ids:
        common &= {l.strip() for l in Path(args.ids).read_text(encoding="utf-8").splitlines() if l.strip()}
    common = sorted(common)
    print(f"공통 문항 {len(common)}개\n")
    print(f"{'시스템':<8} {'문항':>4} {'답변':>4} {'보류':>4} {'오류':>4} {'평균':>5} {'4점+':>5} {'1점':>4}  분포(1~6점)        비용")
    for name, rows in systems.items():
        s = stats([rows[i] for i in common])
        print(f"{name:<8} {s['n']:>4} {s['answered']:>4} {s['withheld']:>4} {s['error']:>4} {s['mean']:>5.2f} "
              f"{s['ge4']:>5} {s['one']:>4}  {s['dist']}  ${s['usd']:.2f}")

    names = list(systems)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            both = [q for q in common if systems[a][q]["score"] is not None and systems[b][q]["score"] is not None]
            if not both:
                continue
            win = sum(systems[a][q]["score"] > systems[b][q]["score"] for q in both)
            lose = sum(systems[a][q]["score"] < systems[b][q]["score"] for q in both)
            ma = sum(systems[a][q]["score"] for q in both) / len(both)
            mb = sum(systems[b][q]["score"] for q in both) / len(both)
            print(f"\n{a} vs {b}: 둘 다 답한 {len(both)}문항, 평균 {ma:.2f} vs {mb:.2f}, "
                  f"{a} 높음 {win} / 같음 {len(both) - win - lose} / {b} 높음 {lose}")
            only_a = [q for q in common if systems[a][q]["note"] == "보류" and systems[b][q]["score"] is not None]
            if only_a:
                sc = [systems[b][q]["score"] for q in only_a]
                print(f"  {a}가 보류한 {len(only_a)}문항에서 {b} 평균 {sum(sc) / len(sc):.2f}, 1~2점 {sum(s <= 2 for s in sc)}")

    print("\n분야별 평균 (답변 수)")
    groups = defaultdict(list)
    for q in common:
        groups[systems[names[0]][q].get("group") or "?"].append(q)
    for group, qs in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        cells = []
        for name in names:
            s = stats([systems[name][q] for q in qs])
            cells.append(f"{name} {s['mean']:.2f}({s['answered']})")
        print(f"  {group:<14} {len(qs):>3}  " + "  ".join(cells))
    return 0


if __name__ == "__main__":
    sys.exit(main())
