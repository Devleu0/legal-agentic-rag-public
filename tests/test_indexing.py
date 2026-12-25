from io import StringIO
import json

import pytest

from legal_agentic_rag.indexing import iter_chunk_batches


def test_iter_chunk_batches_respects_chunk_and_character_limits():
    lines = "\n".join(
        json.dumps({"id": f"chunk-{index}", "text": text})
        for index, text in enumerate(("a" * 4, "b" * 4, "c" * 3))
    )

    char_limited = list(
        iter_chunk_batches(StringIO(lines), batch_size=3, max_batch_chars=7)
    )
    count_limited = list(
        iter_chunk_batches(StringIO(lines), batch_size=2, max_batch_chars=100)
    )

    assert [[chunk["id"] for chunk in batch] for batch in char_limited] == [
        ["chunk-0"],
        ["chunk-1", "chunk-2"],
    ]
    assert [[chunk["id"] for chunk in batch] for batch in count_limited] == [
        ["chunk-0", "chunk-1"],
        ["chunk-2"],
    ]


def test_iter_chunk_batches_rejects_invalid_jsonl():
    with pytest.raises(ValueError, match="line 1"):
        list(iter_chunk_batches(StringIO("{"), batch_size=2, max_batch_chars=10))


def test_indexing_into_qdrant_needs_the_chunk_store_first(tmp_path):
    from dataclasses import replace

    import pytest

    from legal_agentic_rag.config import get_settings
    from legal_agentic_rag.indexing import open_vector_store

    settings = replace(get_settings(), chunk_store_path=tmp_path / "missing.sqlite3")
    with pytest.raises(FileNotFoundError):
        open_vector_store(settings, None)
