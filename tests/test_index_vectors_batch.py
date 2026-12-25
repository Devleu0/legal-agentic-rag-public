import json
from pathlib import Path
from types import SimpleNamespace

from scripts import index_vectors_batch
from scripts.index_vectors_batch import _prepare_jobs, _process_output


class FakeStore:
    def __init__(self, existing_ids=()):
        self._existing_ids = set(existing_ids)
        self.upserts = []
        self.upsert_calls = 0

    def existing_ids(self, ids):
        return self._existing_ids.intersection(ids)

    def upsert_embeddings(self, chunks, embeddings):
        self.upsert_calls += 1
        self.upserts.extend(zip(chunks, embeddings, strict=True))


class FakeDownload:
    def __init__(self, content):
        self.content = content

    def write_to_file(self, path):
        Path(path).write_text(self.content, encoding="utf-8")


def test_batch_output_maps_embeddings_back_to_chunks(tmp_path: Path):
    input_path = tmp_path / "chunks.jsonl"
    chunks = [
        {
            "id": f"chunk-{index}",
            "text": f"법령 조문 {index}",
            "metadata": {"document_title": "예시 법률"},
        }
        for index in range(3)
    ]
    chunks.append(chunks[1])
    input_path.write_text(
        "".join(json.dumps(chunk, ensure_ascii=False) + "\n" for chunk in chunks),
        encoding="utf-8",
    )
    store = FakeStore()
    jobs, planned, duplicates = _prepare_jobs(
        input_path,
        tmp_path,
        store,
        model="test-model",
        batch_size=2,
        max_batch_chars=100,
        max_chunks=None,
    )
    output_lines = []
    for request in _read_jsonl(Path(jobs[0]["input_path"])):
        data = [
            {"index": index, "embedding": [float(index), 1.0]}
            for index, _ in enumerate(request["body"]["input"])
        ]
        output_lines.append(
            json.dumps(
                {
                    "custom_id": request["custom_id"],
                    "response": {
                        "status_code": 200,
                        "body": {"data": data},
                    },
                }
            )
        )
    output_content = "\n".join(output_lines) + "\n"
    output_path = tmp_path / "shard-00000.output.jsonl"
    output_path.write_text("partial", encoding="utf-8")
    client = SimpleNamespace(
        files=SimpleNamespace(
            retrieve=lambda _file_id: SimpleNamespace(
                bytes=len(output_content.encode("utf-8"))
            ),
            content=lambda _file_id: FakeDownload(output_content),
        )
    )
    batch = SimpleNamespace(output_file_id="file-output")

    indexed, failed = _process_output(jobs[0], batch, client, store, tmp_path)

    assert planned == indexed == 3
    assert duplicates == 1
    assert failed == []
    assert output_path.read_text(encoding="utf-8") == output_content
    assert [chunk["id"] for chunk, _ in store.upserts] == [
        "chunk-0",
        "chunk-1",
        "chunk-2",
    ]
    assert store.upsert_calls == 1


def test_batch_jobs_respect_embedding_input_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(index_vectors_batch, "MAX_EMBEDDING_INPUTS_PER_FILE", 2)
    input_path = tmp_path / "chunks.jsonl"
    chunks = [
        {"id": str(index), "text": f"chunk {index}", "metadata": {}}
        for index in range(5)
    ]
    input_path.write_text(
        "".join(json.dumps(chunk) + "\n" for chunk in chunks),
        encoding="utf-8",
    )

    jobs, planned, duplicates = _prepare_jobs(
        input_path,
        tmp_path,
        FakeStore(),
        model="test-model",
        batch_size=1,
        max_batch_chars=100,
        max_chunks=None,
    )

    assert planned == 5
    assert duplicates == 0
    assert [job["chunk_count"] for job in jobs] == [2, 2, 1]


def test_batch_submit_only_starts_one_active_job(tmp_path: Path):
    class FakeFiles:
        def __init__(self):
            self.uploads = 0

        def create(self, file, purpose):
            self.uploads += 1
            return SimpleNamespace(id=f"file-{self.uploads}")

    class FakeBatches:
        def __init__(self):
            self.submissions = 0

        def create(self, **_kwargs):
            self.submissions += 1
            return SimpleNamespace(
                id="batch-1", status="validating", errors=None
            )

    files = FakeFiles()
    batches = FakeBatches()
    client = SimpleNamespace(files=files, batches=batches)
    jobs = []
    for index in range(2):
        input_path = tmp_path / f"job-{index}.jsonl"
        input_path.write_text("{}", encoding="utf-8")
        jobs.append(
            {
                "input_path": str(input_path),
                "input_file_id": None,
                "batch_id": None,
                "status": "prepared",
                "processed": False,
                "chunk_count": 1,
                "request_count": 1,
            }
        )
    manifest_path = tmp_path / "manifest.json"
    manifest = {"jobs": jobs}

    index_vectors_batch._submit_jobs(jobs, client, manifest_path, manifest)

    assert files.uploads == 1
    assert batches.submissions == 1
    assert jobs[0]["batch_id"] == "batch-1"
    assert jobs[1]["batch_id"] is None


def _read_jsonl(path: Path):
    with path.open(encoding="utf-8") as source:
        return [json.loads(line) for line in source]


def test_chunks_missing_from_the_chunk_store_are_not_sent_for_embedding(tmp_path: Path):
    class QdrantLikeStore(FakeStore):
        def not_in_chunk_store(self, ids):
            return {chunk_id for chunk_id in ids if chunk_id == "chunk-1"}

    input_path = tmp_path / "chunks.jsonl"
    input_path.write_text(
        "".join(
            json.dumps({"id": f"chunk-{index}", "text": f"법령 조문 {index}", "metadata": {}}, ensure_ascii=False) + "\n"
            for index in range(3)
        ),
        encoding="utf-8",
    )

    jobs, planned, _ = _prepare_jobs(
        input_path, tmp_path, QdrantLikeStore(), model="test-model", batch_size=10, max_batch_chars=1000, max_chunks=None
    )

    sent = [chunk["id"] for mapping in _read_jsonl(Path(jobs[0]["mapping_path"])) for chunk in mapping["chunks"]]
    assert planned == 2
    assert sent == ["chunk-0", "chunk-2"]
