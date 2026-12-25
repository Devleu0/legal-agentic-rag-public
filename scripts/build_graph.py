import argparse
import logging
from pathlib import Path

from legal_agentic_rag.config import get_settings
from legal_agentic_rag.graph import build_graph_store


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build the SQLite legal-article reference graph from the chunk store."
    )
    parser.add_argument("--chunk-store")
    parser.add_argument("--output")
    args = parser.parse_args()
    settings = get_settings()
    chunk_store_path = (
        settings.chunk_store_path if args.chunk_store is None else Path(args.chunk_store)
    )
    output_path = settings.graph_path if args.output is None else Path(args.output)
    if not chunk_store_path.is_file():
        parser.error(f"Chunk store not found: {chunk_store_path}")
    stats = build_graph_store(chunk_store_path, output_path)
    logging.info("Wrote graph to %s: %s", output_path, stats)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    main()
