"""Measure retrieval quality of the Qdrant collection against the evaluation set.

Question embeddings are cached so repeated runs do not call the embedding API again.

With --regions, a question that names a local government gets that
government's ordinances (regions.region_keys) in place of the ordinances the plain
search found elsewhere, as the API searches them (retrieval.split_search): other
governments' near-identical ordinances never reach its results.
"""

import argparse
import logging
import time
from pathlib import Path

from openai import OpenAI

from legal_agentic_rag.config import get_settings
from legal_agentic_rag.eval.retrieval_eval import (
    cached_embeddings,
    evaluate_retrieval,
    load_eval_set,
)
from legal_agentic_rag.eval.runs import report_path, write_report


def _qdrant_search(settings, args):
    from qdrant_client import QdrantClient

    from legal_agentic_rag.chunk_store import ChunkStore
    from legal_agentic_rag.qdrant_store import QdrantVectorStore

    store = QdrantVectorStore(
        QdrantClient(url=settings.qdrant_url, prefer_grpc=True, timeout=120),
        settings.qdrant_collection,
        ChunkStore(settings.chunk_store_path),
        settings.embedding_model,
        openai_client=None,
        hnsw_ef=args.hnsw_ef,
        oversampling=args.oversampling,
        exclude_short=not args.include_short,
    )
    if not args.regions:
        return store.search_by_vector
    from legal_agentic_rag.regions import region_keys

    def search(embedding, k, question=""):
        results = store.search_by_vector(embedding, k)
        keys = region_keys(question)
        if keys:
            local = store.search_by_vector(embedding, k, ("ordinance",), keys)
            others = [r for r in results if r["metadata"].get("authority_type") != "ordinance"]
            results = sorted([*others, *local], key=lambda r: r["distance"])[:k]
        return results

    return search


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eval-set", default="data/eval/legal_eval_v1.jsonl")
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--output-dir", default="data/eval/reports")
    parser.add_argument("--hnsw-ef", type=int, default=256)
    parser.add_argument("--oversampling", type=float, default=4.0)
    parser.add_argument("--include-short", action="store_true", help="Also search heading-only/short chunks.")
    parser.add_argument("--regions", action="store_true",
                        help="Also search the ordinances of the government the question names.")
    args = parser.parse_args()

    settings = get_settings()
    if not settings.openai_api_key:
        parser.error("OPENAI_API_KEY is required for question embeddings")
    cases = load_eval_set(Path(args.eval_set))
    embeddings = cached_embeddings(
        OpenAI(api_key=settings.openai_api_key),
        settings.embedding_model,
        [case["question"] for case in cases if case["answerable"]],
        settings.processed_dir / "eval_cache" / "question_embeddings.jsonl",
    )

    started = time.perf_counter()
    search = _qdrant_search(settings, args)
    load_seconds = time.perf_counter() - started
    latencies = []

    def timed_search(case, k):
        started = time.perf_counter()
        results = (
            search(embeddings[case["question"]], k, case["question"]) if args.regions else search(embeddings[case["question"]], k)
        )
        latencies.append(time.perf_counter() - started)
        return results

    report = evaluate_retrieval(cases, timed_search, k=args.k)
    # The first query includes index warm-up; report it separately.
    report["timing"] = {
        "backend_load_s": round(load_seconds, 2),
        "first_query_s": round(latencies[0], 2),
        "median_query_s": round(sorted(latencies[1:])[len(latencies[1:]) // 2], 4),
    }
    ranks = [
        row["rank"]
        for row, case in zip(report["cases"], (c for c in cases if c["answerable"]))
        if not case.get("ambiguous")
    ]
    report["summary"]["all_unambiguous"] = {
        "cases": len(ranks),
        "hit@10": round(sum(rank is not None for rank in ranks) / len(ranks), 4),
        "mrr": round(sum(1 / rank for rank in ranks if rank) / len(ranks), 4),
    }
    # "backend" stays in the report so it reads like the older Chroma/Qdrant comparisons.
    report["backend"] = "qdrant"
    report["qdrant_params"] = {"hnsw_ef": args.hnsw_ef, "oversampling": args.oversampling,
                               "exclude_short": not args.include_short, "regions": args.regions}
    report["eval_set"] = args.eval_set

    output_path = write_report(
        report, report_path(args.output_dir, "retrieval_qdrant"), show={"summary": report["summary"], "timing": report["timing"]}
    )
    logging.info("Wrote %s", output_path)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    main()
