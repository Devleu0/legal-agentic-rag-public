"""The second locked held-out set, heldout_v2 (2026-11-25, D-65): 100 everyday questions
nothing has been tuned on, half asked by real people to KLAC, half written from articles
no earlier set uses.

- data/eval/heldout_v2_ai.jsonl (committed): 50 questions on labour, consumer, criminal,
  administrative and privacy law, written from the article text in the chunk store, like
  heldout_v1. None of their articles is expected anywhere in the earlier sets.
- data/eval/heldout_v2_klac.jsonl (committed): which KLAC rows were screened, in the
  order `candidates` lists them, accepted or rejected with a reason, and the articles each
  accepted one rests on. It holds no KLAC text (D-54): only the file, the row and the
  question's sha256.
- data/eval/heldout_v2.jsonl (git-ignored): both halves as one eval set, the KLAC
  questions and answers read from data/eval/klac/raw/ by `build`.

    python scripts\\build_heldout_v2.py candidates     # KLAC rows to screen (git-ignored file)
    python scripts\\build_heldout_v2.py law 근로기준법   # a law's articles, marked when a set uses them
    python scripts\\build_heldout_v2.py article 근로기준법 제26조
    python scripts\\build_heldout_v2.py precedent 2010다12345
    python scripts\\build_heldout_v2.py build          # write data/eval/heldout_v2.jsonl
    python scripts\\build_heldout_v2.py check          # every expected source exists and is in force on AS_OF

No model is called.
"""

import argparse
import hashlib
import json
import random
import re
import sys
from pathlib import Path

from legal_agentic_rag.chunk_store import ChunkStore
from legal_agentic_rag.config import get_settings
from legal_agentic_rag.eval.klac import LICENSE, read_raw
from legal_agentic_rag.eval.runs import read_jsonl

REPO = Path(__file__).resolve().parents[1]
EVAL = REPO / "data/eval"
KLAC = EVAL / "klac"
AI_FILE = EVAL / "heldout_v2_ai.jsonl"
KLAC_FILE = EVAL / "heldout_v2_klac.jsonl"
OUT = EVAL / "heldout_v2.jsonl"
CANDIDATES = KLAC / "heldout_v2_candidates.jsonl"
# Articles must be in force on this day; the KLAC answers must agree with them.
AS_OF = "2026-11-25"
SEED = 20261125
# Sets whose expected articles the AI half must not reuse.
EARLIER_SETS = ["legal_eval_v1.jsonl", "curated_questions.jsonl", "heldout_v1.jsonl", "local_eval_v1.jsonl"]
# KLAC rows already used: the two comparison sets build_klac_eval.py writes, and the
# contract set's source rows (its notes say "공단 상담 1차 1330행").
USED_KLAC_SETS = ["klac_human_eval_v1.jsonl", "klac_by_field_v1.jsonl"]

# (group, accepted questions wanted, KLAC category prefixes). Fields the AI half covers
# (labour, consumer, criminal, administrative) are not in the KLAC files.
GROUPS = [
    ("주택임대차", 13, ["주택·상가임대차>주택임대차"]),
    ("상가임대차", 5, ["주택·상가임대차>상가임대차"]),
    ("계약·대여금", 8, ["계약>"]),
    ("불법행위", 7, ["불법행위>"]),
    ("상속", 6, ["상속과유언>"]),
    ("친족·이혼", 6, ["친족>"]),
    ("민사소송", 3, ["민사소송>"]),
    ("개인회생·파산", 2, ["개인회생>", "파산면책>"]),
]
# Listed per group, in order, for screening: rejects are expected (repealed rules, answers
# that rest on a precedent only), so three times what is wanted.
OVERSAMPLE = 3
# A person's own situation, not a definition (same pattern as build_klac_eval.py).
CASE_LIKE = re.compile(r"(저는|제가|본인|저의|저희|했는데|하였는데|였는데|하였습니다|했습니다|있는데|있습니다|甲|乙)")


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def answer_key(answer: str) -> str:
    """Reworded copies of one question share KLAC's answer, so the answer's start marks them."""
    return re.sub(r"\s", "", answer)[:80]


def used_klac() -> tuple[set[tuple[str, int]], set[str], set[str]]:
    """(file, row) pairs, question hashes and answer keys of the KLAC rows earlier sets use."""
    rows, questions, answers = set(), set(), set()
    for name in USED_KLAC_SETS:
        path = KLAC / name
        if not path.is_file():
            sys.exit(f"{path} is missing: run scripts\\build_klac_eval.py (and --per-field 30) first")
        for case in read_jsonl(path):
            questions.add(sha(case["question"]))
            answers.add(answer_key(case["klac_answer"]))
    for case in read_jsonl(EVAL / "contract_official_v1.jsonl"):
        found = re.search(r"공단 상담 (\d)차 (\d+)행", case.get("note", ""))
        if found:
            rows.add((f"klac_qa_{found.group(1)}.csv", int(found.group(2))))
    return rows, questions, answers


def candidates() -> None:
    raw = read_raw(KLAC / "raw")
    used_rows, used_questions, used_answers = used_klac()
    for row in raw:
        if (row["source_file"], row["row"]) in used_rows:
            used_answers.add(answer_key(row["klac_answer"]))
    rng = random.Random(SEED)
    listed = []
    for group, wanted, prefixes in GROUPS:
        pool = [
            row
            for row in raw
            if any(row["category"].startswith(p) for p in prefixes)
            and row["klac_answer"]
            and 30 <= len(row["question"]) <= 600
            and sha(row["question"]) not in used_questions
            and answer_key(row["klac_answer"]) not in used_answers
        ]
        rng.shuffle(pool)
        pool.sort(key=lambda row: not CASE_LIKE.search(row["question"]))  # stable: case-like first
        seen, chosen = set(), []
        for row in pool:
            key = answer_key(row["klac_answer"])
            if key not in seen:
                seen.add(key)
                chosen.append(row)
            if len(chosen) == wanted * OVERSAMPLE:
                break
        print(f"{group}: {len(chosen)} listed of {len(pool)} unused")
        for order, row in enumerate(chosen, 1):
            listed.append({"candidate": f"{group}#{order:02d}", "group": group, "question_sha256": sha(row["question"]), **row})
    with CANDIDATES.open("w", encoding="utf-8") as f:
        for row in listed:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(len(listed), "candidates ->", CANDIDATES)


def earlier_articles() -> set[tuple[str, str]]:
    found = set()
    for name in EARLIER_SETS:
        for case in read_jsonl(EVAL / name):
            for item in case.get("expected", []):
                if item.get("article_number"):
                    found.add((item.get("document_title", ""), item["article_number"]))
    return found


def store() -> ChunkStore:
    settings = get_settings()
    return ChunkStore(settings.chunk_store_path, settings.article_dates_path)


def show_law(title: str) -> None:
    used = earlier_articles()
    seen = set()
    chunk_store = store()
    for row in chunk_store.connection.execute(
        "SELECT article_number, source_path, effective_date, metadata_json FROM chunks"
        " WHERE document_title = ? AND article_number != '' ORDER BY source_path, rowid",
        (title,),
    ):
        if row["article_number"] in seen:
            continue
        seen.add(row["article_number"])
        heading = json.loads(row["metadata_json"]).get("section_heading", "")
        mark = "USED" if (title, row["article_number"]) in used else ""
        day = chunk_store.article_dates.get(row["source_path"], row["article_number"]) if chunk_store.article_dates else None
        effective = day or row["effective_date"]
        if effective > AS_OF:
            mark = (mark + " FUTURE").strip()
        print(f"{row['article_number']}\t{effective}\t{mark}\t{heading}")
    if not seen:
        print(f"no articles for {title!r}")


def show_article(title: str, article: str) -> None:
    for record in store().find_article(title, article):
        meta = record["metadata"]
        print(f"== {meta['source_path']} effective {meta.get('effective_date', '')}\n{record['text']}\n")


def show_precedent(case_number: str) -> None:
    chunk_store = store()
    for path in chunk_store.precedent_paths(case_number):
        records = [r for r in chunk_store.find_by_source_path(path) if not r["is_short"]]
        print(f"== {path} ({records[0]['metadata'].get('document_title', '') if records else ''})")
        if records:
            print(records[0]["text"][:800], "\n")


def build() -> None:
    raw = {(row["source_file"], row["row"]): row for row in read_raw(KLAC / "raw")}
    ai_cases, klac_cases = read_jsonl(AI_FILE), []
    for spec in read_jsonl(KLAC_FILE):
        if spec["decision"] != "accepted":
            continue
        row = raw[(spec["source_file"], spec["row"])]
        if sha(row["question"]) != spec["question_sha256"]:
            sys.exit(f"{spec['id']}: {spec['source_file']} row {spec['row']} is not the question screened")
        klac_cases.append(
            {
                "id": spec["id"],
                "category": "klac",
                "question": row["question"],
                "answerable": True,
                "expected": spec["expected"],
                "origin": "heldout_v2:klac",
                "ground_truth": row["klac_answer"],
                "ground_truth_source": "klac",
                "klac_category": row["category"],
                "source": f"{spec['source_file']} {spec['row']}행 ({row['source_url']})",
                "license": LICENSE,
                "ambiguous": False,
                "reviewed": False,
                "locked": True,
            }
        )
    # Each half shuffled with the seed, then the two taken in turn: the first N questions
    # (regrade_claims.py --n, a run cut short) hold both sources and every area evenly.
    rng = random.Random(SEED)
    rng.shuffle(ai_cases)
    rng.shuffle(klac_cases)
    cases = [case for pair in zip(ai_cases, klac_cases) for case in pair]
    with OUT.open("w", encoding="utf-8") as f:
        for case in cases:
            f.write(json.dumps(case, ensure_ascii=False) + "\n")
    print(len(cases), "cases ->", OUT)


def check() -> None:
    chunk_store = store()
    problems = []
    specs = [s for s in read_jsonl(KLAC_FILE) if s["decision"] == "accepted"]
    for case in read_jsonl(AI_FILE) + specs:
        for item in case["expected"]:
            if item.get("article_number"):
                records = [
                    r for r in chunk_store.find_article(item["document_title"], item["article_number"])
                    if r["metadata"]["source_path"] == item["source_path"]
                ]
            else:
                records = chunk_store.find_by_source_path(item["source_path"])
            if not records:
                problems.append(f"{case['id']}: {item} is not in the chunk store")
            elif any(r["metadata"].get("effective_date", "") > AS_OF for r in records):
                problems.append(f"{case['id']}: {item} takes effect after {AS_OF}")
    print("\n".join(problems) or "every expected source exists and is in force")
    if problems:
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["candidates", "law", "article", "precedent", "build", "check"])
    parser.add_argument("args", nargs="*")
    args = parser.parse_args()
    if args.command == "candidates":
        candidates()
    elif args.command == "law":
        show_law(*args.args)
    elif args.command == "article":
        show_article(*args.args)
    elif args.command == "precedent":
        show_precedent(*args.args)
    elif args.command == "build":
        build()
    else:
        check()


if __name__ == "__main__":
    main()
