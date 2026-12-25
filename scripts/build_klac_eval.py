"""Pick a human comparison set from the Korea Legal Aid Corporation (KLAC) Q&A files on
data.go.kr: questions people actually asked, with KLAC's own answers to compare ours against.

Reads the two CSV files in data/eval/klac/raw/ (CP949) and writes, in data/eval/klac/:
- klac_human_eval_v1.jsonl: one case per line (question, KLAC answer, laws, precedents)
- klac_human_eval_v1.csv: the same cases as a sheet a person fills in (UTF-8 BOM for Excel)

Leases are our core issue, so they get most of the set; nearby civil issues (money claims,
loans, time limits, jeonse) and other areas (inheritance, family, debt relief, torts) test
general guidance and abstaining. Within each group one question is kept per answer, so
reworded copies of the same question are dropped, and leaves of the category tree take
turns so no single topic fills the group. No model is called.

    python scripts\\build_klac_eval.py
    python scripts\\build_klac_eval.py --per-field 30   # up to 30 from each KLAC field instead
"""

import argparse
import csv
import json
import random
import re
from pathlib import Path

RAW = Path("data/eval/klac/raw")
OUT = Path("data/eval/klac")
SOURCES = {
    "klac_qa_1.csv": "https://www.data.go.kr/data/15130744/fileData.do",
    "klac_qa_2.csv": "https://www.data.go.kr/data/15130747/fileData.do",
}
LICENSE = "공공누리 제4유형(출처표시, 상업적 이용금지, 변경금지) · 대한법률구조공단"
SEED = 20261104

# (group, share of the set, category path prefixes)
GROUPS = [
    ("주택임대차", 155, ["주택·상가임대차>주택임대차"]),
    ("상가임대차", 50, ["주택·상가임대차>상가임대차"]),
    ("돈 받기·소송", 20, ["민사소송>간이소송절차", "민사소송>소송절차", "계약>소비대차(대여금)"]),
    # Only 5 and 10 distinct answered questions exist in these two.
    ("소멸시효", 5, ["민사일반>소멸시효"]),
    ("전세권·민법상 임대차", 10, ["물권>전세권과유치권", "계약>민법상임대차"]),
    ("상속", 15, ["상속과유언"]),
    ("이혼·친족", 15, ["친족"]),
    ("개인회생·파산", 15, ["개인회생", "파산면책"]),
    ("불법행위", 15, ["불법행위"]),
]
# A person's own situation, not a definition ("…의 의의는 무엇인가요?").
CASE_LIKE = re.compile(r"(저는|제가|본인|저의|저희|했는데|하였는데|였는데|하였습니다|했습니다|있는데|있습니다|甲|乙)")


def load() -> list[dict]:
    rows = []
    for name, url in SOURCES.items():
        with open(RAW / name, encoding="cp949", newline="") as f:
            for row in csv.DictReader(f):
                question, answer = row["유사질문"].strip(), row["유사답변"].strip()
                if not (30 <= len(question) <= 600 and answer):
                    continue
                rows.append({
                    "category": row["법률분류"].strip(),
                    "question": question,
                    "klac_answer": answer,
                    "laws": row.get("주요법령", "").strip(),
                    "precedents": row.get("판례", "").strip(),
                    "source_file": name,
                    "source_url": url,
                })
    return rows


def pick(rows: list[dict], size: int, rng: random.Random) -> list[dict]:
    seen_answers, leaves = set(), {}
    rows = rows[:]
    rng.shuffle(rows)
    rows.sort(key=lambda row: not CASE_LIKE.search(row["question"]))  # stable: case-like first
    for row in rows:
        key = row["klac_answer"][:80]
        if key in seen_answers:
            continue
        seen_answers.add(key)
        leaves.setdefault(row["category"], []).append(row)
    queues = list(leaves.values())
    rng.shuffle(queues)
    chosen = []
    while len(chosen) < size and any(queues):
        for queue in queues:
            if queue and len(chosen) < size:
                chosen.append(queue.pop(0))
    return chosen


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--per-field", type=int, metavar="N",
                        help="instead of the groups above, take up to N from each of KLAC's 12 fields "
                             "(writes klac_by_field_v1.*)")
    args = parser.parse_args()
    rows = load()
    rng = random.Random(SEED)
    if args.per_field:
        fields_in_order = list(dict.fromkeys(row["category"].split(">")[0] for row in rows))
        groups = [(field, args.per_field, [field + ">"]) for field in fields_in_order]
        name, id_prefix = "klac_by_field_v1", "KF"
    else:
        groups, name, id_prefix = GROUPS, "klac_human_eval_v1", "KLAC"
    cases = []
    for group, size, prefixes in groups:
        members = [row for row in rows if any(row["category"].startswith(p) for p in prefixes)]
        chosen = pick(members, size, rng)
        if len(chosen) < size:
            print(f"{group}: only {len(chosen)} of {size}")
        cases += [{"group": group, **row} for row in chosen]
    for number, case in enumerate(cases, 1):
        case["id"] = f"{id_prefix}-{number:03d}"
        case["license"] = LICENSE

    fields = ["id", "group", "category", "question", "klac_answer", "laws", "precedents",
              "source_file", "source_url", "license"]
    with open(OUT / f"{name}.jsonl", "w", encoding="utf-8") as f:
        for case in cases:
            f.write(json.dumps({k: case[k] for k in fields}, ensure_ascii=False) + "\n")

    sheet = ["id", "group", "question", "klac_answer", "our_answer", "similarity", "note", "grader"]
    with open(OUT / f"{name}.csv", "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=sheet, extrasaction="ignore")
        writer.writeheader()
        for case in cases:
            writer.writerow(case)

    counts = {}
    for case in cases:
        counts[case["group"]] = counts.get(case["group"], 0) + 1
    print(len(cases), "cases", counts)


if __name__ == "__main__":
    main()
