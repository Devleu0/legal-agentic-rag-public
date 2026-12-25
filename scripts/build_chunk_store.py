import argparse
import logging
import sqlite3
from pathlib import Path

from legal_agentic_rag.chunk_store import build_chunk_store, write_stats
from legal_agentic_rag.config import get_settings
from legal_agentic_rag.eval.runs import iter_jsonl


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build the SQLite chunk store used for text and metadata lookup."
    )
    parser.add_argument("--input")
    parser.add_argument("--output")
    parser.add_argument(
        "--stats-only",
        action="store_true",
        help="Only (re)write the stats table of an existing store (needs no input file).",
    )
    args = parser.parse_args()
    settings = get_settings()
    input_path = (
        settings.processed_dir / "chunks.jsonl"
        if args.input is None
        else Path(args.input)
    )
    output_path = (
        settings.chunk_store_path if args.output is None else Path(args.output)
    )
    if args.stats_only:
        if not output_path.is_file():
            parser.error(f"Chunk store not found: {output_path}")
        connection = sqlite3.connect(output_path)
        write_stats(connection)
        connection.close()
        logging.info("Wrote stats to %s", output_path)
        return
    if not input_path.is_file():
        parser.error(f"Chunk file not found: {input_path}")
    count = build_chunk_store(iter_jsonl(input_path), output_path)
    logging.info("Wrote %s chunks to %s", count, output_path)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    main()
