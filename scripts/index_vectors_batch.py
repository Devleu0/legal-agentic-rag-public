import argparse
import json
import logging
import time
from pathlib import Path
from typing import Any

from openai import OpenAI

from legal_agentic_rag.config import get_settings
from legal_agentic_rag.eval.runs import iter_jsonl
from legal_agentic_rag.indexing import iter_chunk_batches, open_vector_store, store_location

MAX_INPUT_FILE_BYTES = 180_000_000
MAX_REQUESTS_PER_FILE = 50_000
MAX_EMBEDDING_INPUTS_PER_FILE = 45_000
UPSERT_BATCH_SIZE = 2_048


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    with temporary_path.open("w", encoding="utf-8") as output:
        json.dump(payload, output, ensure_ascii=False)
    temporary_path.replace(path)


def _new_job_writer(work_dir: Path, shard_index: int) -> dict[str, Any]:
    input_path = work_dir / f"shard-{shard_index:05d}.input.jsonl"
    mapping_path = work_dir / f"shard-{shard_index:05d}.map.jsonl"
    return {
        "shard_index": shard_index,
        "input_path": str(input_path),
        "mapping_path": str(mapping_path),
        "input": input_path.open("w", encoding="utf-8", newline="\n"),
        "mapping": mapping_path.open("w", encoding="utf-8", newline="\n"),
        "file_bytes": 0,
        "request_count": 0,
        "chunk_count": 0,
    }


def _close_job_writer(writer: dict[str, Any]) -> dict[str, Any]:
    writer["input"].close()
    writer["mapping"].close()
    return {
        "shard_index": writer["shard_index"],
        "input_path": writer["input_path"],
        "mapping_path": writer["mapping_path"],
        "request_count": writer["request_count"],
        "chunk_count": writer["chunk_count"],
        "input_file_id": None,
        "batch_id": None,
        "status": "prepared",
        "processed": False,
    }


def _prepare_jobs(
    input_path: Path,
    work_dir: Path,
    store: Any,
    model: str,
    batch_size: int,
    max_batch_chars: int,
    max_chunks: int | None,
) -> tuple[list[dict[str, Any]], int]:
    jobs: list[dict[str, Any]] = []
    writer: dict[str, Any] | None = None
    shard_index = 0
    planned_chunks = 0
    duplicate_count = 0
    missing_count = 0
    seen_ids: set[str] = set()

    def start_writer() -> dict[str, Any]:
        nonlocal shard_index
        result = _new_job_writer(work_dir, shard_index)
        shard_index += 1
        return result

    with input_path.open(encoding="utf-8") as source:
        for chunks in iter_chunk_batches(source, batch_size, max_batch_chars):
            unique_chunks = []
            for chunk in chunks:
                if chunk["id"] in seen_ids:
                    duplicate_count += 1
                    continue
                seen_ids.add(chunk["id"])
                unique_chunks.append(chunk)
            existing_ids = store.existing_ids(
                [chunk["id"] for chunk in unique_chunks]
            )
            pending = [
                chunk
                for chunk in unique_chunks
                if chunk["id"] not in existing_ids
            ]
            # Qdrant takes each point's payload from the chunk store; a chunk that is
            # not there would fail only after its Batch job was paid for.
            missing = (
                store.not_in_chunk_store([chunk["id"] for chunk in pending])
                if hasattr(store, "not_in_chunk_store")
                else set()
            )
            if missing:
                missing_count += len(missing)
                pending = [chunk for chunk in pending if chunk["id"] not in missing]
            if max_chunks is not None:
                remaining = max_chunks - planned_chunks
                if remaining <= 0:
                    break
                pending = pending[:remaining]
            if not pending:
                continue

            if writer is None:
                writer = start_writer()
            custom_id = f"request-{writer['request_count']:05d}"
            request = {
                "custom_id": custom_id,
                "method": "POST",
                "url": "/v1/embeddings",
                "body": {
                    "model": model,
                    "input": [chunk["text"] for chunk in pending],
                },
            }
            mapping = {
                "custom_id": custom_id,
                "chunks": [
                    {"id": chunk["id"], "metadata": chunk["metadata"]}
                    for chunk in pending
                ],
            }
            request_line = (
                json.dumps(request, ensure_ascii=False, separators=(",", ":"))
                + "\n"
            )
            mapping_line = (
                json.dumps(mapping, ensure_ascii=False, separators=(",", ":"))
                + "\n"
            )
            request_bytes = len(request_line.encode("utf-8"))
            if request_bytes > MAX_INPUT_FILE_BYTES:
                raise ValueError("An embeddings request exceeds the Batch file limit")
            if writer["request_count"] and (
                writer["request_count"] >= MAX_REQUESTS_PER_FILE
                or writer["file_bytes"] + request_bytes > MAX_INPUT_FILE_BYTES
                or writer["chunk_count"] + len(pending)
                > MAX_EMBEDDING_INPUTS_PER_FILE
            ):
                jobs.append(_close_job_writer(writer))
                writer = start_writer()
                custom_id = f"request-{writer['request_count']:05d}"
                request["custom_id"] = custom_id
                mapping["custom_id"] = custom_id
                request_line = (
                    json.dumps(request, ensure_ascii=False, separators=(",", ":"))
                    + "\n"
                )
                mapping_line = (
                    json.dumps(mapping, ensure_ascii=False, separators=(",", ":"))
                    + "\n"
                )
                request_bytes = len(request_line.encode("utf-8"))

            writer["input"].write(request_line)
            writer["mapping"].write(mapping_line)
            writer["file_bytes"] += request_bytes
            writer["request_count"] += 1
            writer["chunk_count"] += len(pending)
            planned_chunks += len(pending)
            if max_chunks is not None and planned_chunks >= max_chunks:
                break

    if writer is not None:
        jobs.append(_close_job_writer(writer))
    if missing_count:
        logging.warning(
            "Skipped %s chunks missing from the chunk store; rebuild it "
            "(scripts/build_chunk_store.py) and run again to index them",
            missing_count,
        )
    return jobs, planned_chunks, duplicate_count


def _load_manifest(
    manifest_path: Path,
    input_path: Path,
    model: str,
    max_chunks: int | None,
) -> dict[str, Any] | None:
    if not manifest_path.is_file():
        return None
    with manifest_path.open(encoding="utf-8") as source:
        manifest = json.load(source)
    expected = (
        str(input_path.resolve()),
        input_path.stat().st_size,
        input_path.stat().st_mtime_ns,
        model,
        max_chunks,
    )
    actual = (
        manifest["input_path"],
        manifest["input_size"],
        manifest["input_mtime_ns"],
        manifest["embedding_model"],
        manifest["max_chunks"],
    )
    if actual != expected:
        raise ValueError(
            f"Existing batch manifest does not match this input or model: "
            f"{manifest_path}"
        )
    return manifest


def _submit_jobs(
    jobs: list[dict[str, Any]], client: OpenAI, manifest_path: Path, manifest
) -> None:
    active_statuses = {
        "validating",
        "in_progress",
        "finalizing",
        "cancelling",
    }
    if any(
        job["batch_id"]
        and (
            job["status"] in active_statuses
            or (job["status"] == "completed" and not job["processed"])
        )
        for job in jobs
    ):
        return
    for job in jobs:
        if job["batch_id"]:
            continue
        if not job["input_file_id"]:
            with Path(job["input_path"]).open("rb") as input_file:
                uploaded = client.files.create(file=input_file, purpose="batch")
            job["input_file_id"] = uploaded.id
            _write_json(manifest_path, manifest)
        batch = client.batches.create(
            input_file_id=job["input_file_id"],
            endpoint="/v1/embeddings",
            completion_window="24h",
        )
        job["batch_id"] = batch.id
        job["status"] = batch.status
        job["errors"] = _batch_error_details(batch)
        _write_json(manifest_path, manifest)
        logging.info(
            "Submitted Batch %s: %s chunks in %s requests (status: %s)",
            batch.id,
            job["chunk_count"],
            job["request_count"],
            batch.status,
        )
        return


def _batch_error_details(batch) -> list[dict[str, str]]:
    return [
        {"code": error.code or "", "message": error.message or ""}
        for error in (batch.errors.data if batch.errors else [])
    ]


def _process_output(
    job: dict[str, Any],
    batch,
    client: OpenAI,
    store: Any,
    work_dir: Path,
) -> tuple[int, list[str]]:
    requests: dict[str, list[dict[str, Any]]] = {}
    for request, mapping in zip(
        iter_jsonl(job["input_path"]),
        iter_jsonl(job["mapping_path"]),
        strict=True,
    ):
        custom_id = request["custom_id"]
        if custom_id != mapping["custom_id"]:
            raise ValueError(f"Batch mapping mismatch for {custom_id}")
        texts = request["body"]["input"]
        chunks = mapping["chunks"]
        if len(texts) != len(chunks):
            raise ValueError(f"Batch chunk mapping mismatch for {custom_id}")
        requests[custom_id] = [
            {
                "id": metadata["id"],
                "text": text,
                "metadata": metadata["metadata"],
            }
            for text, metadata in zip(texts, chunks, strict=True)
        ]

    if not batch.output_file_id:
        return 0, list(requests)
    output_path = work_dir / f"shard-{job['shard_index']:05d}.output.jsonl"
    output_file = client.files.retrieve(batch.output_file_id)
    if (
        not output_path.is_file()
        or output_path.stat().st_size != output_file.bytes
    ):
        client.files.content(batch.output_file_id).write_to_file(output_path)
    succeeded: set[str] = set()
    indexed_chunks = 0
    pending_chunks: list[dict[str, Any]] = []
    pending_embeddings: list[list[float]] = []

    def flush_embeddings() -> None:
        if pending_chunks:
            store.upsert_embeddings(pending_chunks, pending_embeddings)
            pending_chunks.clear()
            pending_embeddings.clear()

    with output_path.open(encoding="utf-8") as output:
        for line_number, line in enumerate(output, start=1):
            try:
                result = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(
                    f"Invalid Batch output JSONL at {output_path}:{line_number}"
                ) from error
            custom_id = result["custom_id"]
            if custom_id not in requests:
                raise ValueError(f"Unexpected Batch response ID: {custom_id}")
            response = result.get("response") or {}
            if response.get("status_code") != 200:
                continue
            chunks = requests[custom_id]
            data = sorted(response["body"]["data"], key=lambda item: item["index"])
            if [item["index"] for item in data] != list(range(len(chunks))):
                raise ValueError(f"Embedding indices do not match {custom_id}")
            pending_chunks.extend(chunks)
            pending_embeddings.extend(item["embedding"] for item in data)
            succeeded.add(custom_id)
            indexed_chunks += len(chunks)
            if len(pending_chunks) >= UPSERT_BATCH_SIZE:
                flush_embeddings()
    flush_embeddings()
    failed = sorted(set(requests) - succeeded)
    return indexed_chunks, failed


def _cleanup_processed_job(job: dict[str, Any]) -> None:
    if job.get("failed_custom_ids"):
        return
    paths = [
        Path(job["input_path"]),
        Path(job["mapping_path"]),
        Path(job["input_path"]).with_name(
            f"shard-{job['shard_index']:05d}.output.jsonl"
        ),
    ]
    for path in paths:
        path.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build a resumable vector index using the OpenAI Batch API."
    )
    parser.add_argument("--input")
    parser.add_argument("--work-dir")
    parser.add_argument("--batch-size", type=int, default=512)
    parser.add_argument("--max-batch-chars", type=int, default=100_000)
    parser.add_argument("--max-chunks", type=int)
    parser.add_argument("--poll-interval", type=int, default=60)
    args = parser.parse_args()
    if (
        args.batch_size < 1
        or args.max_batch_chars < 1
        or args.poll_interval < 1
        or (args.max_chunks is not None and args.max_chunks < 1)
    ):
        parser.error(
            "--batch-size, --max-batch-chars, --poll-interval, and "
            "--max-chunks must be positive"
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
    work_dir = (
        settings.processed_dir / "batch_index"
        if args.work_dir is None
        else Path(args.work_dir)
    )
    work_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = work_dir / "manifest.json"
    client = OpenAI(api_key=settings.openai_api_key)
    # Chunks already in the collection are skipped.
    store = open_vector_store(settings, client)
    manifest = _load_manifest(
        manifest_path, input_path, settings.embedding_model, args.max_chunks
    )
    if manifest is None:
        jobs, planned_chunks, duplicate_count = _prepare_jobs(
            input_path,
            work_dir,
            store,
            settings.embedding_model,
            args.batch_size,
            args.max_batch_chars,
            args.max_chunks,
        )
        manifest = {
            "input_path": str(input_path.resolve()),
            "input_size": input_path.stat().st_size,
            "input_mtime_ns": input_path.stat().st_mtime_ns,
            "embedding_model": settings.embedding_model,
            "max_chunks": args.max_chunks,
            "planned_chunks": planned_chunks,
            "duplicate_chunks": duplicate_count,
            "jobs": jobs,
        }
        _write_json(manifest_path, manifest)
        logging.info(
            "Prepared %s new chunks in %s Batch jobs",
            planned_chunks,
            len(jobs),
        )
        if duplicate_count:
            logging.warning(
                "Skipped %s duplicate chunk IDs in the source JSONL",
                duplicate_count,
            )
    jobs = manifest["jobs"]
    _submit_jobs(jobs, client, manifest_path, manifest)

    while True:
        pending = False
        for job in jobs:
            if (
                job["processed"]
                or not job["batch_id"]
                or job["status"] in {"failed", "expired", "cancelled"}
            ):
                continue
            batch = client.batches.retrieve(job["batch_id"])
            job["status"] = batch.status
            job["output_file_id"] = batch.output_file_id
            job["error_file_id"] = batch.error_file_id
            job["errors"] = _batch_error_details(batch)
            if batch.status == "completed":
                indexed, failed_ids = _process_output(
                    job, batch, client, store, work_dir
                )
                job["indexed_chunks"] = indexed
                job["failed_custom_ids"] = failed_ids
                job["processed"] = True
                _write_json(manifest_path, manifest)
                _cleanup_processed_job(job)
                logging.info(
                    "Completed Batch %s: indexed %s chunks; failed requests: %s",
                    batch.id,
                    indexed,
                    len(failed_ids),
                )
            elif batch.status in {"failed", "expired", "cancelled"}:
                logging.error(
                    "Batch %s ended with status %s (errors: %s; error file: %s)",
                    batch.id,
                    batch.status,
                    job["errors"],
                    batch.error_file_id,
                )
            else:
                pending = True
        _write_json(manifest_path, manifest)
        _submit_jobs(jobs, client, manifest_path, manifest)
        pending = any(
            not job["processed"]
            and (
                not job["batch_id"]
                or job["status"]
                in {"validating", "in_progress", "finalizing", "cancelling"}
                or job["status"] == "completed"
            )
            for job in jobs
        )
        if not pending:
            break
        logging.info("Waiting for outstanding Batch jobs")
        time.sleep(args.poll_interval)

    failures = [
        job
        for job in jobs
        if job["status"] != "completed" or job.get("failed_custom_ids")
    ]
    if failures:
        details = ", ".join(
            f"{job['batch_id']} status={job['status']} "
            f"failed_requests={len(job.get('failed_custom_ids', []))} "
            f"errors={job.get('errors', [])} "
            f"error_file={job.get('error_file_id')}"
            for job in failures
        )
        raise RuntimeError(
            f"Batch indexing did not complete cleanly: {details}. "
            f"State preserved at {manifest_path}"
        )
    total_indexed = sum(job.get("indexed_chunks", 0) for job in jobs)
    logging.info(
        "Indexed %s chunks into %s",
        total_indexed,
        store_location(settings),
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    main()
