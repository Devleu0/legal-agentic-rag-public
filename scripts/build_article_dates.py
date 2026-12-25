"""Write each statute article's effective date to data/article_dates.sqlite3.

Reads the raw statutes (legalize-kr-main), not the chunk store, so neither the chunks
nor their embeddings change; the API reads the file when it is there
(ARTICLE_DATES_PATH) and otherwise gives every article its law's date. No API cost;
a few minutes. See article_dates.py for how a date is worked out.
"""

import argparse
from pathlib import Path

from legal_agentic_rag.article_dates import build
from legal_agentic_rag.config import get_settings
from legal_agentic_rag.parser import iter_markdown_files


def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-root", type=Path, default=settings.raw_markdown_dir)
    parser.add_argument("--output", type=Path, default=settings.article_dates_path)
    args = parser.parse_args()
    statutes = args.raw_root / "legalize-kr-main"
    if not statutes.is_dir():
        raise SystemExit(f"Raw statutes not found: {statutes}")
    count = build(args.raw_root, iter_markdown_files(statutes), args.output)
    print(f"{count} article dates -> {args.output}")


if __name__ == "__main__":
    main()
