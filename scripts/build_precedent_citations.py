import argparse
import logging
from pathlib import Path

from legal_agentic_rag.config import get_settings
from legal_agentic_rag import precedent_citations


def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(
        description="Build the precedent-cites-precedent index from the 참조판례 sections (D-69). "
        "Free and local: no model or embedding calls."
    )
    parser.add_argument("--chunk-store", type=Path, default=settings.chunk_store_path)
    parser.add_argument("--output", type=Path, default=settings.precedent_citations_path)
    parser.add_argument("--rebuild", action="store_true", help="drop a finished or half-built index and start over")
    args = parser.parse_args()
    if not args.chunk_store.is_file():
        parser.error(f"Chunk store not found: {args.chunk_store}")
    stats = precedent_citations.build(args.chunk_store, args.output, args.rebuild, logging.info)
    logging.info("Wrote %s: %s", args.output, stats)
    print(stats)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    main()
