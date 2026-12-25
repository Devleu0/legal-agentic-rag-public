"""Measure how well the trust decision separates good retrievals from bad ones.

For every evaluation question this runs the same retrieval the API runs
(named articles, vector search per source type, then one graph hop), scores it with assess_trust, and records
whether the expected source was actually found. A good trust score is high
when the source was found and low when it was not, and low for every
unanswerable question: the API answers all of them, with a warning below the threshold.

Question embeddings are cached (see evaluate_retrieval.py), so reruns cost nothing.
With --rewrite each question is also reworded into legal terms with candidate
articles (legal_agentic_rag.rewrite); the rewordings and their embeddings are
cached too, so only the first run calls the chat model.
With --answer every question gets an answer written from its sources
(cached), and the articles it names are checked against them
(legal_agentic_rag.answer_check).
--limit runs the first N questions; --max-cost-krw stops the run once
the model calls made so far would cost more than that.
--model runs every text model step (rewording, source check, answer) on one model
(Claude through the Anthropic API, others through Timely), with its own rewording cache.
"""

import argparse
import logging
from pathlib import Path

from openai import OpenAI
from qdrant_client import QdrantClient

from legal_agentic_rag import llm
from legal_agentic_rag.chunk_store import ChunkStore
from legal_agentic_rag.regions import named_agencies, region_keys
from legal_agentic_rag.config import get_settings, with_model
from legal_agentic_rag.eval.cost import CostCap
from legal_agentic_rag.eval.retrieval_eval import cached_embeddings, load_eval_set, matches_expected
from legal_agentic_rag.eval.runs import JsonCache, cache_key, report_path, write_report
from legal_agentic_rag.answer_check import check_articles
from legal_agentic_rag.graph import KnowledgeGraph
from legal_agentic_rag.orchestrator import select_sources
from legal_agentic_rag.prompts import answer_prompt
from legal_agentic_rag.qdrant_store import QdrantVectorStore
from legal_agentic_rag.retrieval import retrieve
from legal_agentic_rag.rewrite import PROMPT as REWRITE_PROMPT
from legal_agentic_rag.rewrite import Interpretation, parse_interpretation
from legal_agentic_rag.verify import PROMPT as VERIFY_PROMPT
from legal_agentic_rag.verify import QUOTE_RULE
from legal_agentic_rag.verify import Verification, candidates, verify
from legal_agentic_rag.trust import assess_trust


def interpret(question: str, client, model: str) -> Interpretation:
    """rewrite.interpret, except that a failed call stops the run. The API goes on with
    the question as written, but here that fallback would be cached and stand in for the
    rewording in every later run (D-66)."""
    return parse_interpretation(question, llm.ask_json(client, model, question, REWRITE_PROMPT))


def cached_interpretations(client, model: str, questions: list[str], cache_path: Path) -> dict[str, Interpretation]:
    """Rewordings cached by question; a cached one made with another prompt or model is redone."""
    cache = JsonCache(cache_path, indent=1)
    version = cache_key(model, REWRITE_PROMPT)[:12]
    missing = [question for question in dict.fromkeys(questions) if cache.get(question, {}).get("version") != version]
    for index, question in enumerate(missing, start=1):
        cache.put(question, {**interpret(question, client, model).to_dict(), "version": version})
        if index % 25 == 0 or index == len(missing):
            logging.info("Reworded %s/%s questions", index, len(missing))
            cache.save()
    return {
        question: Interpretation(**{k: v for k, v in cache[question].items() if k != "version"}) for question in questions
    }


class VerificationCache:
    """Verifier answers keyed by question and the exact sources checked."""

    def __init__(self, client, model: str, path: Path):
        self.client, self.model = client, model
        self.cache = JsonCache(path, save_every=25)
        self.failed = 0

    def __call__(self, question: str, sources: list[dict]) -> Verification:
        ids = [source["id"] for source in candidates(sources)]
        key = cache_key(self.model, VERIFY_PROMPT, str(QUOTE_RULE), question, *ids)
        if key not in self.cache:
            verification = verify(question, sources, self.client, self.model)
            if verification.failed:
                # Not cached, so the next run reads these sources again (D-66).
                self.failed += 1
                return verification
            self.cache.put(key, verification.to_dict())
        return Verification(**self.cache[key])

    def save(self) -> None:
        self.cache.save()


class AnswerCache:
    """Answers keyed by the model, its effort and the exact prompt it was given."""

    def __init__(self, client, model: str, effort: str, path: Path):
        self.client, self.model, self.effort = client, model, effort
        self.cache = JsonCache(path, save_every=25)

    def __call__(self, prompt: str) -> str:
        key = cache_key(self.model, self.effort, prompt)
        if key not in self.cache:
            self.cache.put(key, llm.ask(self.client, self.model, prompt, effort=self.effort))
        return self.cache[key]

    def save(self) -> None:
        self.cache.save()


def summarize_answers(rows: list[dict]) -> dict:
    """How often answers name articles their sources do not back, before and after
    the one rewrite."""
    answered = [row for row in rows if row.get("article_check")]
    flagged = [row for row in answered if row["article_check"]["unsupported"]]
    count = lambda selected: f"{len(selected)}/{len(answered)}"
    return {
        "answered": len(answered),
        "naming_articles": count([row for row in answered if row["article_check"]["checked"]]),
        "with_unsupported_before_rewrite": count([row for row in answered if row["first_article_check"]["unsupported"]]),
        "with_unsupported": count(flagged),
        "with_unsupported_when_found": f"{sum(row['found'] for row in flagged)}/{sum(row['found'] for row in answered)}",
        "mentions": sum(row["article_check"]["checked"] for row in answered),
        "mentions_by_status": {
            status: sum(m["status"] == status for row in answered for m in row["article_check"]["mentions"])
            for status in ("source", "mentioned", "unsupported")
        },
    }


def summarize(rows: list[dict], threshold: float) -> dict:
    def rate(selected, predicate):
        return round(sum(map(predicate, selected)) / len(selected), 4) if selected else None

    answerable = [row for row in rows if row["answerable"] and not row["ambiguous"]]
    found = [row for row in answerable if row["found"]]
    missed = [row for row in answerable if not row["found"]]
    # Since 2026-11-11 the service answers every question (docs/decisions.md D-26). The
    # keys below keep their old names so reports stay comparable: "answered" now means
    # at or above the threshold, shown without the low-confidence warning, and
    # "withheld" means below it, shown with the warning.
    answered = lambda row: row["score"] >= threshold
    summary = {
        "threshold": threshold,
        "answerable_cases": len(answerable),
        "found_rate": rate(answerable, lambda row: row["found"]),
        # Of questions whose source was found, how many were answered (want high).
        "answered_when_found": rate(found, answered),
        # Of questions whose source was missed, how many were still answered (want low).
        "answered_when_missed": rate(missed, answered),
        "unanswerable_withheld": rate([row for row in rows if not row["answerable"]], lambda row: not answered(row)),
        "by_category": {},
    }
    # Gate 0 of the frontend plan: everyday questions (not article lookups, not unanswerable).
    everyday = [row for row in rows if row["answerable"] and row["category"] != "article_lookup"]
    everyday_missed = [row for row in everyday if not row["found"]]
    count = lambda selected, predicate: f"{sum(map(predicate, selected))}/{len(selected)}"
    summary["gate0"] = {
        "everyday_found": count(everyday, lambda row: row["found"]),
        "statute_found": count([row for row in everyday if row["category"] == "statute"], lambda row: row["found"]),
        "found_and_answered": count(everyday, lambda row: row["found"] and answered(row)),
        "answered_when_missed": count(everyday_missed, answered),
        "unanswerable_withheld": count([row for row in rows if not row["answerable"]], lambda row: not answered(row)),
        "article_lookup_withheld": count([row for row in rows if row["category"] == "article_lookup"], lambda row: not answered(row)),
    }
    for category in sorted({row["category"] for row in rows}):
        selected = [row for row in rows if row["category"] == category]
        summary["by_category"][category] = {
            "cases": len(selected),
            "found": rate(selected, lambda row: row["found"]) if selected[0]["answerable"] else None,
            "withheld": rate(selected, lambda row: not answered(row)),
        }
    return summary


def labels(rows: list[dict]) -> dict:
    """How many got each label, and how many sit exactly on the confirmed floor."""
    from legal_agentic_rag.trust import CONFIRMED_FLOOR

    counts = {label: sum(row["assessment"]["label"] == label for row in rows) for label in ("sufficient", "moderate", "insufficient")}
    return {**counts, "on_confirmed_floor": sum(row["score"] == CONFIRMED_FLOOR for row in rows)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eval-set", default="data/eval/legal_eval_v1.jsonl")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--output-dir", default="data/eval/reports")
    parser.add_argument("--rewrite", action="store_true", help="Also search the question's legal rewording.")
    parser.add_argument("--threshold", type=float, help="Override TRUST_THRESHOLD.")
    parser.add_argument("--verify", action="store_true", help="Also ask the model which sources answer the question.")
    parser.add_argument("--answer", action="store_true", help="Write answers for answered questions and check their articles.")
    parser.add_argument("--limit", type=int, help="Only the first N questions.")
    parser.add_argument("--max-cost-krw", type=float, help="Stop once the model calls so far cost more than this.")
    parser.add_argument("--model", help="Run every text model step on this model, e.g. gpt-6.2-sol (default: the configured ones).")
    args = parser.parse_args()

    settings = get_settings()
    if args.model:
        settings = with_model(settings, args.model)
    threshold = settings.trust_threshold if args.threshold is None else args.threshold
    cases = load_eval_set(Path(args.eval_set))[: args.limit]
    # OpenAI only embeds; the rewording, the reader and the answer are Claude.
    embedder = OpenAI(api_key=settings.openai_api_key)
    client = llm.client_for(args.model) if args.model else llm.make_client(settings.anthropic_api_key)
    cost = CostCap(client, embedder, args.max_cost_krw) if args.max_cost_krw is not None else None
    cache_dir = settings.processed_dir / "eval_cache"
    questions = [case["question"] for case in cases]
    embeddings = cached_embeddings(embedder, settings.embedding_model, questions, cache_dir / "question_embeddings.jsonl")
    interpretations: dict[str, Interpretation] = {}
    rewritten_embeddings: dict[str, list[float]] = {}
    if args.rewrite:
        interpretations = cached_interpretations(client, settings.chat_model, questions, cache_dir / (f"rewrites_{args.model}.json" if args.model else "rewrites.json"))
        rewritten_embeddings = cached_embeddings(
            embedder,
            settings.embedding_model,
            [interpretation.query for interpretation in interpretations.values()],
            cache_dir / "rewrite_embeddings.jsonl",
        )
    chunk_store = ChunkStore(settings.chunk_store_path, settings.article_dates_path)
    store = QdrantVectorStore(
        QdrantClient(url=settings.qdrant_url, prefer_grpc=True, timeout=120),
        settings.qdrant_collection,
        chunk_store,
        settings.embedding_model,
        openai_client=None,
    )
    graph = KnowledgeGraph.load(settings.graph_path)
    verifier = VerificationCache(client, settings.verify_model_name, cache_dir / "verifications.json") if args.verify else None
    writer = (
        AnswerCache(client, settings.answer_model_name, settings.answer_effort, cache_dir / "answers.json")
        if args.answer
        else None
    )

    rows = []
    for case in cases:
        vector = embeddings[case["question"]]
        interpretation = interpretations.get(case["question"])
        retrieval = retrieve(
            case["question"],
            lambda k, types, *where: store.search_by_vector(vector, k, types, *where),
            store,
            graph,
            chunk_store,
            args.top_k,
            rewritten=(
                (lambda k, types, *where: store.search_by_vector(rewritten_embeddings[interpretation.query], k, types, *where))
                if interpretation
                else None
            ),
            guessed_articles=interpretation.articles if interpretation else None,
            distances=(lambda ids: store.distances(vector, ids)) if interpretation else None,
            regions=region_keys(case["question"]),
            laws=interpretation.laws if interpretation else None,
            # The laws' articles are ranked against the rewording, as the API does.
            rewording_distances=(
                (lambda ids: store.distances(rewritten_embeddings.get(interpretation.query, vector), ids))
                if interpretation
                else None
            ),
        )
        sources = retrieval.sources()
        verification = verifier(case["question"], retrieval.for_reading()) if verifier else None
        assessment = assess_trust(retrieval, threshold, verification, named_agencies(case["question"]), case["question"])
        answer = check = first_check = None
        answer_sources = sources
        # Every question is answered, as the API does with its default settings (D-26, web
        # search off): below the threshold the answer is shown with a warning, not withheld.
        # Before 12-08 only questions at or above it were answered, so earlier reports
        # dropped the low ones and measured a system residents never used.
        if writer:
            supporting = assessment.supporting
            # As the API writes it: from the confirmed sources and a few others, numbered
            # from 1 (the report keeps that numbering in answer_source_ids).
            answer_sources = select_sources(sources, supporting, settings.answer_extra_sources)
            answer = writer(answer_prompt(case["question"], answer_sources, supporting))
            first = check_articles(answer, answer_sources, graph)
            first_check, final = first.to_dict(), first
            if first.unsupported:  # the same one rewrite the API does
                avoid = list(dict.fromkeys(f"{m.law} {m.article}" for m in first.unsupported))
                answer = writer(answer_prompt(case["question"], answer_sources, supporting, avoid))
                final = check_articles(answer, answer_sources, graph)
            check = final.to_dict()
        rows.append(
            {
                "id": case["id"],
                "category": case["category"],
                "question": case["question"],
                "answerable": case["answerable"],
                "ambiguous": case.get("ambiguous", False),
                "found": any(
                    matches_expected(source["metadata"], expected)
                    for source in sources
                    for expected in case["expected"]
                ),
                "score": assessment.trust_score,
                "low_confidence": assessment.trust_score < threshold,
                "assessment": assessment.to_dict(),
                "vector": [
                    {
                        "similarity": round(1 - result["distance"], 4),
                        "authority": result["metadata"].get("authority_type"),
                        "title": result["metadata"].get("document_title"),
                        "article": result["metadata"].get("article_number", ""),
                    }
                    for result in retrieval.vector_results
                ],
                "graph_count": len(retrieval.graph_results),
                "interpretation": interpretation.to_dict() if interpretation else None,
                "verification": verification.to_dict() if verification else None,
                # The expected source is among those the verifier said answer the question.
                "verified_found": bool(verification) and any(
                    matches_expected(source["metadata"], expected)
                    for source in sources
                    if source["id"] in verification.supporting
                    for expected in case["expected"]
                ),
                "guessed": [
                    f"{result['metadata'].get('document_title')} {result['metadata'].get('article_number')} ({1 - result['distance']:.3f})"
                    for result in retrieval.guessed_results
                ],
                "scoped": [
                    f"{result['metadata'].get('document_title')} {result['metadata'].get('article_number')} ({1 - result['distance']:.3f})"
                    for result in retrieval.scoped_results
                ],
                "answer": answer,
                # The sources the answer's [n] markers point to, numbered from 1 (compare.cited_texts).
                "answer_source_ids": [source["id"] for source in answer_sources] if answer else None,
                "article_check": check,
                "first_article_check": first_check,
                "article_matches": [
                    f"{result['metadata'].get('document_title')} {result['metadata'].get('article_number')}"
                    for result in retrieval.article_results
                ],
            }
        )

    if verifier:
        verifier.save()
    summary = summarize(rows, threshold)
    summary["labels"] = labels(rows)
    if verifier:
        # Questions scored low because the verifier could not be read, not because of the sources.
        summary["verify_failed"] = verifier.failed
    if cost:
        summary["cost_krw"] = round(cost.krw)
        summary["model_calls"] = cost.calls
    if writer:
        writer.save()
        summary["answers"] = summarize_answers(rows)
    report = {
        "summary": summary,
        "rewrite": args.rewrite,
        "verify": args.verify,
        "answer": args.answer,
        "models": {"rewrite": settings.chat_model, "verify": settings.verify_model_name, "answer": settings.answer_model_name},
        "cases": rows,
    }
    # trust_<step>_..._<time>.json for the steps that ran (--rewrite, --verify, --answer).
    flags = [name for name, on in (("rewrite", args.rewrite), ("verify", args.verify), ("answer", args.answer)) if on]
    output_path = write_report(report, report_path(args.output_dir, "_".join(["trust", *flags])), show=report["summary"])
    logging.info("Wrote %s", output_path)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    main()
