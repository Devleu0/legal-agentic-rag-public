"""Write the local-government names that ordinances belong to, one per line.

Ordinance titles start with the government that made them ("서울특별시 강동구
어린이 통학로 … 조례", "파주시 통ㆍ리ㆍ반 설치 및 운영 조례"), so the names are read
from the titles in the chunk store: the first word, and the second when the first
is a metropolitan government. Names behind too few titles are dropped as noise.

With --raw-root it also writes, from the folders of the raw collections:
- region_pairs.txt: "광역 기초" per line (ordinance-kr-main/{광역}/{기초}), so a name
  the question uses ("동구") maps to the governments it can be, and a search can
  keep to their ordinances (regions.region_keys, the Qdrant "region" payload).
- rule_agencies.txt: the ministries and agencies that issue administrative rules
  (admrule-kr-main/{부}/{기관}), to tell when a question names one (regions.named_agencies).
"""

import argparse
import collections
import re
import sqlite3
from pathlib import Path

NAME = re.compile(r"^[가-힣]+(?:특별시|광역시|특별자치시|특별자치도|통합특별시|도|시|군|구)$")
METROPOLITAN = re.compile(r"(?:특별시|광역시|특별자치시|특별자치도|통합특별시|도)$")
# Title words that end like a place name but are not one: "여성친화도시 조성 조례",
# "개인택시 운송사업 …", "문화지구", "자치구", and run-together names ("서울특별시동작구").
NOT_A_NAME = re.compile(r"(?:도시|택시|지구|특구|기구|가구|복구)$|^(?:낚시|공동구|자치구)$|(?:특별시|광역시).")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chunk-store", default="data/processed/chunks.sqlite3")
    parser.add_argument("--output", default="src/legal_agentic_rag/regions.txt")
    parser.add_argument("--min-titles", type=int, default=5)
    parser.add_argument("--raw-root", help="Also write region_pairs.txt and rule_agencies.txt from data/raw_markdown")
    args = parser.parse_args()
    if args.raw_root:
        write_folder_lists(Path(args.raw_root), Path(args.output).parent)

    connection = sqlite3.connect(args.chunk_store)
    counts: collections.Counter[str] = collections.Counter()
    for (title,) in connection.execute("SELECT DISTINCT document_title FROM chunks WHERE authority_type = 'ordinance'"):
        words = (title or "").split()
        if not words or not NAME.match(words[0]):
            continue
        counts[words[0]] += 1
        if METROPOLITAN.search(words[0]) and len(words) > 1 and NAME.match(words[1]) and words[1][-1] in "시군구":
            counts[words[1]] += 1
    names = sorted(name for name, count in counts.items() if count >= args.min_titles and not NOT_A_NAME.search(name))
    Path(args.output).write_text("\n".join(names) + "\n", encoding="utf-8")
    print(f"Wrote {len(names)} names to {args.output}")


# Folders that are not one government or agency.
SKIP_FOLDERS = {"_미상", "충청광역연합"}
# Admin rule folders that are not an agency people name for a rule's issuer.
NOT_AGENCIES = {"대법원", "대통령", "국무총리", "헌법재판소", "정부산하기관및위원회"}


def write_folder_lists(raw_root: Path, package_dir: Path) -> None:
    ordinances = raw_root / "ordinance-kr-main"
    pairs = sorted(
        f"{metro.name} {local.name}"
        for metro in ordinances.iterdir()
        if metro.is_dir() and metro.name not in SKIP_FOLDERS and not metro.name.startswith(".")
        for local in metro.iterdir()
        if local.is_dir()
    )
    (package_dir / "region_pairs.txt").write_text("\n".join(pairs) + "\n", encoding="utf-8")
    rules = raw_root / "admrule-kr-main"
    agencies = sorted(
        {
            folder.name
            for ministry in rules.iterdir()
            if ministry.is_dir() and not ministry.name.startswith(".")
            for folder in (ministry, *(f for f in ministry.iterdir() if f.is_dir()))
            if not folder.name.startswith("_") and folder.name not in NOT_AGENCIES
        }
    )
    (package_dir / "rule_agencies.txt").write_text("\n".join(agencies) + "\n", encoding="utf-8")
    print(f"Wrote {len(pairs)} region pairs and {len(agencies)} agencies to {package_dir}")


if __name__ == "__main__":
    main()
