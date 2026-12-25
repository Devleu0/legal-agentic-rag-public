import json
from typing import Any, Iterator, TextIO

def open_vector_store(settings: Any, openai_client: Any) -> Any:
    """The Qdrant collection the indexing scripts write to and the API searches. It
    needs the chunk store first, since it reads each chunk's filter fields from there."""
    from legal_agentic_rag.chunk_store import ChunkStore
    from legal_agentic_rag.qdrant_store import open_for_indexing

    if not settings.chunk_store_path.is_file():
        raise FileNotFoundError(
            f"Build the chunk store first (scripts/build_chunk_store.py): {settings.chunk_store_path}"
        )
    return open_for_indexing(
        settings.qdrant_url,
        settings.qdrant_collection,
        ChunkStore(settings.chunk_store_path),
        settings.embedding_model,
        openai_client,
    )


def store_location(settings: Any) -> str:
    return f"Qdrant {settings.qdrant_url} / {settings.qdrant_collection}"


def iter_chunk_batches(
    source: TextIO, batch_size: int, max_batch_chars: int
) -> Iterator[list[dict[str, Any]]]:
    if batch_size < 1 or max_batch_chars < 1:
        raise ValueError("batch_size and max_batch_chars must be positive")

    batch: list[dict[str, Any]] = []
    batch_chars = 0
    for line_number, line in enumerate(source, start=1):
        try:
            chunk = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"Invalid JSONL at line {line_number}") from error
        chunk_chars = len(chunk["text"])
        if batch and (
            len(batch) >= batch_size
            or batch_chars + chunk_chars > max_batch_chars
        ):
            yield batch
            batch = []
            batch_chars = 0
        batch.append(chunk)
        batch_chars += chunk_chars
    if batch:
        yield batch
