"""Compare this service with a general model asked directly, on the evaluation set.

Systems:
- claude: the model our answers are written with (settings.answer_model_name, Claude
  Sonnet 5.5) at the same effort, asked the question with BASELINE_PROMPT. With the same
  model on both sides, a difference is what search, the source check and the trust
  score add, not a difference between models.
- claude_web: the same, with Claude's web search tool.
- ours: answers from a trust report made with
  `scripts/evaluate_trust.py --rewrite --verify --answer` (withheld questions count as withheld).

Reports before 2026-11-05 compared against GPT (systems gpt, gpt_web, gpt-4o-mini); GPT
is no longer used, and those reports stay as they were.

Every answer is scored by legal_agentic_rag.eval.compare: cited the expected source,
named an article number that does not exist, withheld an unanswerable question.
With --judge-model each answered everyday question is also graded (correct / partial /
wrong, and whether it states any point of law falsely). The judge reads the expected
articles, the sources our answer cites with [n] and the articles any answer names, as
of --as-of, and a false statement counts only with a sentence quoted from them
(compare.GROUNDED_JUDGE_PROMPT). --reference-only grades against the reference answer
alone, as reports before 2026-11-04 did. Baseline answers and judgments are cached, so
reruns only score.
"""

import argparse
import glob
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from legal_agentic_rag import llm
from legal_agentic_rag.chunk_store import ChunkStore
from legal_agentic_rag.config import get_settings, with_model
from legal_agentic_rag.eval.cost import CostCap
from legal_agentic_rag.eval.compare import (
    BASELINE_PROMPT,
    GROUNDED_JUDGE_PROMPT,
    JUDGE_PROMPT,
    blind,
    judge,
    judge_sources,
    score_answer,
    summarize,
)
from legal_agentic_rag.eval.judging import judge_client
from legal_agentic_rag.eval.retrieval_eval import load_eval_set
from legal_agentic_rag.eval.runs import JsonCache, cache_key, report_path, write_report
from legal_agentic_rag.graph import KnowledgeGraph

# "alone": the --model given (or the answer model) asked directly, no tools; for runs that
# compare models, where "claude" would be the wrong name.
TOOLS = {"claude": None, "claude_web": [llm.WEB_SEARCH_TOOL], "alone": None}


def ask_all(client, model: str, effort: str, system: str, questions: list[str], cache_path: Path) -> dict[str, str]:
    cache = JsonCache(cache_path)
    key = lambda question: cache_key(system, model, effort, BASELINE_PROMPT, question)
    missing = [q for q in dict.fromkeys(questions) if key(q) not in cache]

    def ask(question: str) -> tuple[str, str]:
        return question, llm.ask(client, model, BASELINE_PROMPT + question, effort=effort, tools=TOOLS[system])

    with ThreadPoolExecutor(max_workers=8) as pool:
        for index, (question, answer) in enumerate(pool.map(ask, missing), start=1):
            cache.put(key(question), answer)
            if index % 25 == 0 or index == len(missing):
                logging.info("%s: %s/%s answered", system, index, len(missing))
                cache.save()
    return {question: cache[key(question)] for question in questions}


def judge_all(client, model: str, items: list[tuple[str, ...]], cache_path: Path):
    """items: (question, reference, answer) for the reference-only judge, or (question,
    reference, answer, sources, as_of) for the grounded one. Returns the judgments by cache
    key, and the key function."""
    # A free judge (Gemini Flash Lite) allows few requests a day: every judgment is saved as
    # it comes, so a run stopped at the quota keeps them and the next run goes on.
    cache = JsonCache(cache_path, save_every=1)
    prompt = lambda item: GROUNDED_JUDGE_PROMPT if len(item) > 3 else JUDGE_PROMPT
    key = lambda item: cache_key(model, prompt(item), *item)
    missing = [item for item in dict.fromkeys(items) if key(item) not in cache]

    def run(item):
        return item, judge(client, model, *item)

    workers = 8 if model.startswith("claude-") else 2
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for index, (item, judgment) in enumerate(pool.map(run, missing), start=1):
            if judgment is not None:
                cache.put(key(item), judgment)
            if index % 25 == 0 or index == len(missing):
                logging.info("judged %s/%s", index, len(missing))
    return {key(item): cache[key(item)] for item in items if key(item) in cache}, key


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eval-set", default="data/eval/legal_eval_v1.jsonl")
    parser.add_argument("--ours", help="Trust report with answers (default: the latest one).")
    # `--systems` with none grades only our answers (half the judge's cost when re-measuring).
    parser.add_argument("--systems", nargs="*", default=["claude", "claude_web"], choices=sorted(TOOLS))
    parser.add_argument("--output-dir", default="data/eval/reports")
    parser.add_argument("--judge-model", help="Grade answers with this model, e.g. claude-sonnet-5-5 or gemini-3.5-flash-lite (free, GEMINI_API_KEY).")
    parser.add_argument("--reference-only", action="store_true", help="Grade against the reference answer alone (old judge).")
    parser.add_argument("--as-of", default=date.today().isoformat(), help="The date the judge reads the law at.")
    parser.add_argument("--model", help="Ask this model directly instead of the answer model, e.g. gpt-6.2-sol (use with --systems alone).")
    parser.add_argument("--max-cost-krw", type=float, help="Stop once the baseline calls so far cost more than this.")
    args = parser.parse_args()

    settings = get_settings()
    if args.model:
        settings = with_model(settings, args.model)
    cases = [case for case in load_eval_set(Path(args.eval_set)) if case["category"] != "article_lookup"]
    ours_path = Path(args.ours or sorted(glob.glob("data/eval/reports/trust_rewrite_verify_answer_*.json"))[-1])
    ours_report = json.loads(ours_path.read_text(encoding="utf-8"))
    threshold = ours_report["summary"]["threshold"]
    ours = {row["id"]: row.get("answer") if row["score"] >= threshold else None for row in ours_report["cases"]}
    # The sources our answers' [n] markers point to, numbered from 1 (reports from 2026-11-04 on).
    ours_source_ids = {row["id"]: row.get("answer_source_ids") for row in ours_report["cases"]}

    if args.judge_model and not args.judge_model.startswith(("claude-", "gemini-")):
        parser.error("--judge-model must be a Claude (claude-...) or Gemini (gemini-...) model: GPT is no longer used")
    client = llm.client_for(args.model) if args.model else llm.make_client(settings.anthropic_api_key)
    cost = CostCap(client, None, args.max_cost_krw) if args.max_cost_krw is not None else None
    graph = KnowledgeGraph.load(settings.graph_path)
    chunk_store = ChunkStore(settings.chunk_store_path, settings.article_dates_path)
    cache_path = settings.processed_dir / "eval_cache" / "baselines.json"

    answers = {"ours": {case["question"]: ours.get(case["id"]) for case in cases}}
    for system in args.systems:
        answers[system] = ask_all(
            client,
            settings.answer_model_name,
            settings.answer_effort,
            system,
            [case["question"] for case in cases],
            cache_path,
        )

    scored_by = {
        (system, case["id"]): score_answer(case, by_question[case["question"]], graph, chunk_store)
        for system, by_question in answers.items()
        for case in cases
    }
    if args.judge_model:
        # Graded blind: without our source markers (new cache keys, so this re-grades).
        items: dict[tuple[str, str], tuple[str, ...]] = {}
        for system in answers:
            for case in cases:
                scored = scored_by[(system, case["id"])]
                if not case["answerable"] or not case.get("ground_truth") or scored["abstained"]:
                    continue
                plain = (case["question"], case["ground_truth"], blind(answers[system][case["question"]]))
                items[(system, case["id"])] = (
                    plain
                    if args.reference_only
                    else (
                        *plain,
                        judge_sources(
                            case,
                            scored["mentions"],
                            graph,
                            chunk_store,
                            answers[system][case["question"]],
                            ours_source_ids.get(case["id"]) if system == "ours" else None,
                        ),
                        args.as_of,
                    )
                )
        judgments, key = judge_all(
            judge_client(args.judge_model, client), args.judge_model, list(items.values()), settings.processed_dir / "eval_cache" / "judgments.json"
        )
        for place, item in items.items():
            if key(item) in judgments:
                scored_by[place]["judgment"] = judgments[key(item)]

    report = {
        "model": settings.answer_model_name,
        "judge_model": args.judge_model,
        "answer_model": ours_report.get("models", {}).get("answer"),
        "judge": None if not args.judge_model else "reference_only" if args.reference_only else f"grounded as of {args.as_of}",
        "ours_report": str(ours_path),
        "cost_krw": round(cost.krw) if cost else None,
        "summary": {},
        "cases": [],
    }
    rows = {system: [] for system in answers}
    for case in cases:
        entry = {"id": case["id"], "category": case["category"], "question": case["question"], "answerable": case["answerable"]}
        for system, by_question in answers.items():
            answer = by_question[case["question"]]
            scored = scored_by[(system, case["id"])]
            rows[system].append({"category": case["category"], "answerable": case["answerable"], **scored})
            entry[system] = {"answer": answer, **scored}
        report["cases"].append(entry)
    report["summary"] = {system: summarize(system_rows) for system, system_rows in rows.items()}

    output_path = write_report(report, report_path(args.output_dir, "compare"), show=report["summary"])
    logging.info("Wrote %s", output_path)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    main()
