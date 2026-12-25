import argparse
import logging
from pathlib import Path

from openai import OpenAI

from legal_agentic_rag.config import get_settings
from legal_agentic_rag.indexing import iter_chunk_batches, open_vector_store, store_location


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Embed parsed chunks and upsert them into the vector store."
    )
    parser.add_argument("--input")
    parser.add_argument("--batch-size", type=int, default=512)
    parser.add_argument("--max-batch-chars", type=int, default=100_000)
    parser.add_argument("--max-chunks", type=int)
    parser.add_argument(
        "--skip-existing",
        action="store_true",
        help="Skip chunk IDs already present in the vector store.",
    )
    args = parser.parse_args()
    if args.batch_size < 1 or args.max_batch_chars < 1 or (
        args.max_chunks is not None and args.max_chunks < 1
    ):
        parser.error(
            "--batch-size, --max-batch-chars, and --max-chunks must be positive"
        )

    settings = get_settings()
    if not settings.openai_api_key:
        parser.error("Set OPENAI_API_KEY before indexing")
    input_path = (
        settings.processed_dir / "chunks.jsonl"
        if args.input is None
        else Path(args.input)
    )
    if not input_path.is_file():
        parser.error(f"Chunk file not found: {input_path}")
    store = open_vector_store(settings, OpenAI(api_key=settings.openai_api_key))
    indexed = 0
    with input_path.open(encoding="utf-8") as source:
        for batch in iter_chunk_batches(
            source, args.batch_size, args.max_batch_chars
        ):
            if args.skip_existing:
                existing_ids = store.existing_ids(
                    [chunk["id"] for chunk in batch]
                )
                batch = [
                    chunk for chunk in batch if chunk["id"] not in existing_ids
                ]
            if hasattr(store, "not_in_chunk_store"):
                missing = store.not_in_chunk_store([chunk["id"] for chunk in batch])
                if missing:
                    logging.warning(
                        "Skipping %s chunks missing from the chunk store; rebuild it first",
                        len(missing),
                    )
                    batch = [chunk for chunk in batch if chunk["id"] not in missing]
            if args.max_chunks is not None:
                remaining = args.max_chunks - indexed
                if remaining <= 0:
                    break
                batch = batch[:remaining]
            if not batch:
                continue
            store.upsert(batch, batch_size=args.batch_size)
            indexed += len(batch)
            logging.info("Indexed %s chunks", indexed)
            if args.max_chunks is not None and indexed >= args.max_chunks:
                break
    logging.info("Indexed %s chunks into %s", indexed, store_location(settings))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    main()
