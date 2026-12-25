import uuid
from typing import Any

from openai import OpenAI
from qdrant_client import QdrantClient, models

from legal_agentic_rag.chunk_store import ChunkStore
from legal_agentic_rag.regions import region_of

EMBEDDING_DIMENSIONS = 1536
# On-disk payload indexes: in RAM these cost ~1.5GB for 3.9M points on a 16GB machine.
_KEYWORD = models.KeywordIndexParams(type=models.KeywordIndexType.KEYWORD, on_disk=True)
_BOOL = models.BoolIndexParams(type=models.BoolIndexType.BOOL, on_disk=True)
PAYLOAD_INDEXES = {
    "authority_type": _KEYWORD,
    "document_title": _KEYWORD,
    "source_path": _KEYWORD,
    "article_number": _KEYWORD,
    "is_short": _BOOL,
    "is_duplicate": _BOOL,
    # Ordinances only: "대구광역시/동구" (regions.region_of), to search one government's.
    "region": _KEYWORD,
}


def point_id(chunk_id: str) -> str:
    """Map a sha256 chunk id to a Qdrant UUID point id (first 128 bits)."""
    return str(uuid.UUID(chunk_id[:32]))


def chunk_payload(record: dict[str, Any]) -> dict[str, Any]:
    """Filterable fields only; text and full metadata stay in the chunk store."""
    metadata = record["metadata"]
    region = region_of(metadata["source_path"])
    return {
        **({"region": region} if region else {}),
        "chunk_id": record["id"],
        "authority_type": metadata["authority_type"],
        "document_title": metadata["document_title"],
        "source_path": metadata["source_path"],
        "article_number": metadata.get("article_number", ""),
        "effective_date": metadata.get("effective_date", ""),
        "is_short": record["is_short"],
        "is_duplicate": record["duplicate_of"] is not None,
    }


def create_collection(client: QdrantClient, name: str, bulk_load: bool) -> None:
    """Create the collection with int8 vectors in RAM and float32 originals on disk.

    With bulk_load, HNSW indexing is disabled until enable_indexing is called,
    which is much faster than indexing while millions of points arrive.
    """
    client.create_collection(
        collection_name=name,
        vectors_config=models.VectorParams(
            size=EMBEDDING_DIMENSIONS,
            distance=models.Distance.COSINE,
            on_disk=True,
        ),
        quantization_config=models.ScalarQuantization(
            scalar=models.ScalarQuantizationConfig(
                type=models.ScalarType.INT8, quantile=0.99, always_ram=True
            )
        ),
        hnsw_config=models.HnswConfigDiff(m=16, ef_construct=100, on_disk=False),
        optimizers_config=models.OptimizersConfigDiff(
            indexing_threshold=0 if bulk_load else None
        ),
        on_disk_payload=True,
    )
    for field, schema in PAYLOAD_INDEXES.items():
        client.create_payload_index(name, field_name=field, field_schema=schema)


def enable_indexing(client: QdrantClient, name: str) -> None:
    client.update_collection(
        collection_name=name,
        optimizers_config=models.OptimizersConfigDiff(indexing_threshold=20_000),
    )


class QdrantVectorStore:
    def __init__(
        self,
        client: QdrantClient,
        collection: str,
        chunk_store: ChunkStore,
        embedding_model: str,
        openai_client: OpenAI,
        hnsw_ef: int = 256,
        oversampling: float = 4.0,
        exclude_short: bool = True,
    ):
        """Defaults were chosen on the evaluation set (data/eval): hnsw_ef=256 with
        4x oversampling matches exact search, and skipping heading-only/"삭제"
        chunks (is_short) improves hit@10. Duplicate-body chunks are kept because
        identical ordinance articles of different municipalities are distinct sources.
        """
        self.client = client
        self.collection = collection
        self.chunk_store = chunk_store
        self.embedding_model = embedding_model
        self.openai_client = openai_client
        self.search_params = models.SearchParams(
            hnsw_ef=hnsw_ef,
            quantization=models.QuantizationSearchParams(
                rescore=True, oversampling=oversampling
            ),
        )
        self.query_filter = (
            models.Filter(
                must_not=[
                    models.FieldCondition(key="is_short", match=models.MatchValue(value=True))
                ]
            )
            if exclude_short
            else None
        )

    def embed(self, query: str) -> list[float]:
        response = self.openai_client.embeddings.create(
            model=self.embedding_model, input=[query]
        )
        return response.data[0].embedding

    def search(
        self, query: str, top_k: int = 5, authority_types: tuple[str, ...] | None = None
    ) -> list[dict[str, Any]]:
        return self.search_by_vector(self.embed(query), top_k, authority_types)

    def search_by_vector(
        self,
        vector: list[float],
        top_k: int = 5,
        authority_types: tuple[str, ...] | None = None,
        regions: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """regions keeps to the ordinances of those governments ("대구광역시/동구")."""
        points = self.client.query_points(
            collection_name=self.collection,
            query=vector,
            limit=top_k,
            search_params=self.search_params,
            query_filter=self._filter(authority_types, regions),
            with_payload=["chunk_id"],
        ).points
        records = {
            record["id"]: record
            for record in self.chunk_store.get([point.payload["chunk_id"] for point in points])
        }
        return [
            {
                "id": point.payload["chunk_id"],
                "text": records[point.payload["chunk_id"]]["text"],
                "metadata": records[point.payload["chunk_id"]]["metadata"],
                # Cosine distance (1 - similarity): smaller is closer.
                "distance": 1.0 - point.score,
            }
            for point in points
            if point.payload["chunk_id"] in records
        ]

    def distances(self, vector: list[float], chunk_ids: list[str]) -> dict[str, float]:
        """Cosine distance from a query vector to the given chunks, for ranking
        results found another way (a rewritten query, a named article) against
        the question as asked."""
        if not chunk_ids:
            return {}
        points = self.client.query_points(
            collection_name=self.collection,
            query=vector,
            limit=len(chunk_ids),
            search_params=self.search_params,
            query_filter=models.Filter(
                must=[models.HasIdCondition(has_id=[point_id(chunk_id) for chunk_id in chunk_ids])]
            ),
            with_payload=["chunk_id"],
        ).points
        return {point.payload["chunk_id"]: 1.0 - point.score for point in points}

    def _filter(
        self, authority_types: tuple[str, ...] | None, regions: list[str] | None = None
    ) -> models.Filter | None:
        if not authority_types and not regions:
            return self.query_filter
        must = [
            models.FieldCondition(key="authority_type", match=models.MatchAny(any=list(authority_types)))
        ] if authority_types else []
        if regions:
            must.append(models.FieldCondition(key="region", match=models.MatchAny(any=list(regions))))
        return models.Filter(
            must=must,
            must_not=self.query_filter.must_not if self.query_filter else None,
        )

    def get(self, ids: list[str]) -> list[dict[str, Any]]:
        return [
            {"id": record["id"], "text": record["text"], "metadata": record["metadata"]}
            for record in self.chunk_store.get(ids)
        ]

    def not_in_chunk_store(self, ids: list[str]) -> set[str]:
        """Ids the chunk store lacks: their points could not get a payload, so the
        indexing scripts skip them before paying for an embedding."""
        return set(ids) - self.chunk_store.existing(list(dict.fromkeys(ids)))

    def upsert(self, chunks: list[dict[str, Any]], batch_size: int = 64) -> None:
        """Embed and store chunks."""
        unique = list({chunk["id"]: chunk for chunk in chunks}.values())
        for offset in range(0, len(unique), batch_size):
            batch = unique[offset : offset + batch_size]
            response = self.openai_client.embeddings.create(
                model=self.embedding_model, input=[chunk["text"] for chunk in batch]
            )
            self.upsert_embeddings(batch, [item.embedding for item in response.data])

    def upsert_embeddings(
        self, chunks: list[dict[str, Any]], embeddings: list[list[float]]
    ) -> None:
        if len(chunks) != len(embeddings):
            raise ValueError("Each chunk must have exactly one embedding")
        records = {record["id"]: record for record in self.chunk_store.get([c["id"] for c in chunks])}
        missing = [chunk["id"] for chunk in chunks if chunk["id"] not in records]
        if missing:
            raise ValueError(f"{len(missing)} chunks are missing from the chunk store")
        self.client.upsert(
            collection_name=self.collection,
            points=[
                models.PointStruct(
                    id=point_id(chunk["id"]),
                    vector=embedding,
                    payload=chunk_payload(records[chunk["id"]]),
                )
                for chunk, embedding in zip(chunks, embeddings)
            ],
        )

    def existing_ids(self, ids: list[str]) -> set[str]:
        if not ids:
            return set()
        unique_ids = list(dict.fromkeys(ids))
        points = self.client.retrieve(
            collection_name=self.collection,
            ids=[point_id(chunk_id) for chunk_id in unique_ids],
            with_payload=["chunk_id"],
        )
        return {point.payload["chunk_id"] for point in points}


def open_for_indexing(url: str, collection: str, chunk_store: ChunkStore, embedding_model: str,
                      openai_client: OpenAI) -> QdrantVectorStore:
    """The store the indexing scripts write to; the collection is created when missing
    and an existing one is used as it is, so points already there are kept."""
    client = QdrantClient(url=url, prefer_grpc=True, timeout=300)
    if not client.collection_exists(collection):
        create_collection(client, collection, bulk_load=False)
    return QdrantVectorStore(client, collection, chunk_store, embedding_model, openai_client)
