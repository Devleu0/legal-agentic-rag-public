from types import SimpleNamespace

from qdrant_client import QdrantClient

from legal_agentic_rag.chunk_store import ChunkStore, build_chunk_store
from legal_agentic_rag.qdrant_store import (
    EMBEDDING_DIMENSIONS,
    QdrantVectorStore,
    create_collection,
    point_id,
)

LONG_BODY = "사용자는 근로자를 해고하려면 적어도 30일 전에 예고를 하여야 한다."


def _chunk(chunk_id, text, article, authority_type="statute"):
    return {
        "id": chunk_id,
        "text": text,
        "metadata": {
            "document_id": "doc",
            "document_title": "근로기준법",
            "authority_type": authority_type,
            "source_path": "law.md",
            "article_number": article,
        },
    }


def _vector(position):
    vector = [0.0] * EMBEDDING_DIMENSIONS
    vector[position] = 1.0
    return vector


class _FakeEmbeddings:
    def __init__(self, vector):
        self.vector = vector

    def create(self, model, input):
        return SimpleNamespace(data=[SimpleNamespace(embedding=self.vector)])


def _store(tmp_path, query_vector=None, exclude_short=False):
    ids = ["a" * 64, "b" * 64, "c" * 64]
    chunks = [
        _chunk(ids[0], f"##### 제26조\n{LONG_BODY}", "제26조"),
        _chunk(ids[1], f"##### 제27조\n{LONG_BODY}", "제27조", "precedent"),
        _chunk(ids[2], "##### 제28조\n삭제", "제28조"),
    ]
    build_chunk_store(chunks, tmp_path / "chunks.sqlite3")
    client = QdrantClient(":memory:")
    create_collection(client, "legal_chunks", bulk_load=False)
    store = QdrantVectorStore(
        client,
        "legal_chunks",
        ChunkStore(tmp_path / "chunks.sqlite3"),
        "text-embedding-3-small",
        SimpleNamespace(embeddings=_FakeEmbeddings(query_vector or _vector(0))),
        exclude_short=exclude_short,
    )
    store.upsert_embeddings(chunks, [_vector(0), _vector(1), _vector(2)])
    return store, ids


def test_point_id_is_a_stable_uuid():
    assert point_id("0123456789abcdef" * 4) == "01234567-89ab-cdef-0123-456789abcdef"


def test_search_returns_chunk_store_text_and_metadata(tmp_path):
    store, ids = _store(tmp_path)

    results = store.search("해고 예고", top_k=2)

    assert len(results) == 2
    assert results[0]["id"] == ids[0]
    assert results[0]["metadata"]["article_number"] == "제26조"
    assert results[0]["text"].startswith("##### 제26조")
    assert abs(results[0]["distance"]) < 1e-6


def test_exclude_short_skips_short_chunks_but_keeps_duplicates(tmp_path):
    store, ids = _store(tmp_path, query_vector=_vector(2), exclude_short=True)

    found = {result["id"] for result in store.search("삭제된 조문", top_k=3)}

    # ids[2] is short ("삭제"); ids[1] duplicates ids[0]'s body but is kept.
    assert found == {ids[0], ids[1]}


def test_get_and_existing_ids(tmp_path):
    store, ids = _store(tmp_path)

    assert [record["id"] for record in store.get([ids[1], ids[0]])] == [ids[1], ids[0]]
    assert store.existing_ids([ids[0], "f" * 64, ids[0]]) == {ids[0]}


def test_search_can_be_limited_to_source_types(tmp_path):
    store, ids = _store(tmp_path)

    found = [result["id"] for result in store.search("해고 예고", top_k=3, authority_types=("precedent",))]

    assert found == [ids[1]]


def test_indexing_opens_an_existing_collection_without_recreating_it(tmp_path, monkeypatch):
    from legal_agentic_rag import qdrant_store

    client = QdrantClient(":memory:")
    create_collection(client, "legal_chunks", bulk_load=False)
    client.upsert("legal_chunks", points=[qdrant_store.models.PointStruct(id=point_id("a" * 64), vector=_vector(0), payload={"chunk_id": "a" * 64})])
    monkeypatch.setattr(qdrant_store, "QdrantClient", lambda **kwargs: client)
    build_chunk_store([_chunk("a" * 64, f"##### 제26조\n{LONG_BODY}", "제26조")], tmp_path / "chunks.sqlite3")

    store = qdrant_store.open_for_indexing("http://unused", "legal_chunks", ChunkStore(tmp_path / "chunks.sqlite3"), "model", None)

    assert store.existing_ids(["a" * 64, "b" * 64]) == {"a" * 64}
