import argparse
import json
import logging
from pathlib import Path

from legal_agentic_rag.config import get_settings
from legal_agentic_rag.parser import iter_chunks


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convert source Markdown files into JSONL legal chunks."
    )
    parser.add_argument("--max-files", type=int)
    parser.add_argument("--output")
    args = parser.parse_args()
    if args.max_files is not None and args.max_files < 1:
        parser.error("--max-files must be positive")

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    settings = get_settings()
    output_path = (
        settings.processed_dir / "chunks.jsonl"
        if args.output is None
        else Path(args.output)
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with output_path.open("w", encoding="utf-8") as output:
        for chunk in iter_chunks(settings.raw_markdown_dir, args.max_files):
            output.write(json.dumps(chunk.to_dict(), ensure_ascii=False) + "\n")
            count += 1
    logging.info("Wrote %s chunks to %s", count, output_path)


if __name__ == "__main__":
    main()
