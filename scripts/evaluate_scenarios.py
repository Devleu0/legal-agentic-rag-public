"""Score case handling on the case scenarios (v3 hypothesis H3).

Systems:
- ours: the case agent (POST /case flow, run in-process): the first message, one
  round of questions answered by a simulated person from the scenario's facts, then
  the answer.
- claude: the model our answers are written with (Claude Sonnet 5.5, same effort)
  asked the first message directly (it cannot ask back).
- claude_facts: the same, given the message with every scenario fact written out, as a
  person who already knew what mattered might write it.
Reports before 2026-11-05 ran these on GPT (gpt, gpt_facts, gpt_agent, gpt_skill,
gpt_mcp); GPT is no longer used. Those names are still read with --from-report. The
tool-agent baselines ("law MCP", "MCP + 스킬", "우리 엔진을 MCP로") were removed on
2026-11-21 without a Claude run (docs/decisions.md D-58); their GPT result is in
docs/evaluation/history.md.

Each answer is scored by legal_agentic_rag.eval.scenarios: required actions and wrong
claims judged by --judge-model, deadlines and stray dates or amounts checked in code.
Baseline answers and judgments are cached; our agent is run fresh every time.

To lower the judge's own bias:
- --blind: every answer becomes the same plain text with no system names (our answer
  and its steps card read like any other answer), the judge prompt no longer mentions
  a steps card, and the items to check get neutral ids in a shuffled order.
- --judges [MODEL ...]: several judges; an item counts when most of them say so
  (a tie counts against the answer: a required action not found, a wrong claim made).
  With no models listed: the configured chat model (Claude Sonnet 5.5), plus a Google
  model when GEMINI_API_KEY is in .env (a missing key is reported).
  The report gives how often the judges agree and whether longer answers score higher.
"""

import argparse
import json
import logging
import random
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from openai import OpenAI

from legal_agentic_rag import llm
from legal_agentic_rag.case import classify_issue, extract_facts
from legal_agentic_rag.chunk_store import ChunkStore
from legal_agentic_rag.config import get_settings
from legal_agentic_rag.eval import judging
from legal_agentic_rag.eval.runs import JsonCache, cache_key, report_path, write_report
from legal_agentic_rag.eval.scenarios import (
    BASELINE_PROMPT,
    BLIND_JUDGE_PROMPT,
    JUDGE_PROMPT,
    TODAY,
    ask_score,
    judge,
    judge_prompt_input,
    load_scenarios,
    score,
    shown,
    simulate,
    situation,
    summarize,
)
from legal_agentic_rag.graph import KnowledgeGraph
from legal_agentic_rag.main import _vector_store
from legal_agentic_rag.orchestrator import LegalOrchestrator

BASELINES = {"claude": False, "claude_facts": True}
# The systems of reports before 2026-11-05, run on GPT: only rescored (--from-report).
GPT_SYSTEMS = ["gpt", "gpt_facts", "gpt_agent", "gpt_skill", "gpt_mcp"]


def run_ours(settings, client, embedder, scenarios: list[dict], workers: int) -> dict[str, dict]:
    """client: Claude for every text call; embedder: OpenAI for the embeddings."""
    local = threading.local()

    def orchestrator() -> LegalOrchestrator:
        # One per thread: the graph and chunk store hold SQLite connections, and a
        # connection shared across threads returned broken rows.
        if not hasattr(local, "orchestrator"):
            chunk_store, graph = ChunkStore(settings.chunk_store_path, settings.article_dates_path), KnowledgeGraph.load(settings.graph_path)
            local.orchestrator = LegalOrchestrator(
                settings, client, _vector_store(settings, embedder, chunk_store), graph, chunk_store
            )
        return local.orchestrator

    def run(scenario):
        result = simulate(
            scenario,
            extract=lambda message, issue: extract_facts(message, issue, client, settings.chat_model, today=TODAY),
            answer=lambda question, facts, articles: orchestrator().query(question, 5, facts, articles),
            classify=lambda message: classify_issue(message, client, settings.chat_model),
        )
        logging.info("ours %s: asked %s, %s", scenario["id"], result["asked"], result["status"])
        return scenario["id"], result

    # Built once here first: the OpenAI client imports its parts on first use, and
    # threads doing that at once failed (KeyError: 'openai.resources').
    orchestrator()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return dict(pool.map(run, scenarios))


def run_baseline(settings, client, system: str, scenarios: list[dict], cache_path: Path) -> dict[str, str]:
    cache = JsonCache(cache_path)
    texts = {s["id"]: situation(s, BASELINES[system]) for s in scenarios}
    model, effort = settings.answer_model_name, settings.answer_effort
    key = lambda text: cache_key(model, effort, BASELINE_PROMPT, text)

    def ask(text):
        return text, llm.ask(client, model, text, BASELINE_PROMPT, effort=effort)

    missing = [t for t in dict.fromkeys(texts.values()) if key(t) not in cache]
    with ThreadPoolExecutor(max_workers=8) as pool:
        for text, answer in pool.map(ask, missing):
            cache.put(key(text), answer)
    cache.save()
    return {scenario_id: cache[key(text)] for scenario_id, text in texts.items()}


def judge_all(model: str, items: list[tuple[dict, str]], cache_path: Path, blind: bool = False):
    """Judgments of every (scenario, answer) by one model, cached by model, prompt and input."""
    cache = JsonCache(cache_path)
    prompt = BLIND_JUDGE_PROMPT if blind else JUDGE_PROMPT
    key = lambda scenario, answer: cache_key(model, prompt, judge_prompt_input(scenario, answer, blind))
    missing = list({key(s, a): (s, a) for s, a in items if key(s, a) not in cache}.values())
    # Blind: hand the answers over in a shuffled order, not system by system.
    if blind:
        random.Random(f"order:{model}").shuffle(missing)
    call = judging.caller(model)

    def run(item):
        try:
            return key(*item), judge(call, *item, blind=blind)
        except Exception as error:  # one failed call should not lose the others
            logging.warning("%s failed on %s: %s", model, item[0]["id"], error)
            return key(*item), None

    with ThreadPoolExecutor(max_workers=8) as pool:
        for item_key, judgment in pool.map(run, missing):
            if judgment is not None:
                cache.put(item_key, judgment)
    cache.save()
    return {key(s, a): cache[key(s, a)] for s, a in items if key(s, a) in cache}, key


def combine(scenario: dict, judgments: dict[str, dict | None]) -> dict | None:
    """Majority of the judges that answered. A tie counts against the answer."""
    given = [j for j in judgments.values() if j]
    if not given:
        return None
    return {
        "actions": {a["id"]: judging.majority([j["actions"][a["id"]] for j in given], tie=False) for a in scenario["actions"]},
        "wrong": {w["id"]: judging.majority([j["wrong"][w["id"]] for j in given], tie=True) for w in scenario.get("wrong", [])},
        "reason": " / ".join(f"{model}: {j['reason']}" for model, j in judgments.items() if j),
    }


def judge_report(rows: list[dict]) -> dict:
    """How far the judges agree, and whether answer length goes with the score.
    rows: one per answered (scenario, system), with each judge's judgment and pass,
    the combined score and the answer's plain-text length."""
    judges = list(dict.fromkeys(model for row in rows for model in row["judges"]))
    complete = [row for row in rows if all(row["judges"].get(model) for model in judges)]
    item_labels = {model: [] for model in judges}
    passed_labels = {model: [] for model in judges}
    for row in complete:
        for model in judges:
            judgment = row["judges"][model]
            item_labels[model] += [*judgment["actions"].values(), *judgment["wrong"].values()]
            passed_labels[model].append(row["passed_by"][model])
    result = {
        "judges": judges,
        "answers_judged_by_all": len(complete),
        "items": judging.agreement(item_labels) if len(judges) > 1 else None,
        "passed": judging.agreement(passed_labels) if len(judges) > 1 else None,
    }
    length = {}
    for system in [None, *dict.fromkeys(row["system"] for row in rows)]:
        part = [row for row in rows if system is None or row["system"] == system]
        xs = [row["length"] for row in part]
        share = [sum(row["scored"]["actions"].values()) / max(1, len(row["scored"]["actions"])) for row in part]
        passed = [float(row["scored"]["passed"]) for row in part]
        length[system or "all"] = {
            "answers": len(part),
            "mean_length": round(sum(xs) / len(xs)) if xs else None,
            "pearson_length_actions": judging.pearson(xs, share),
            "spearman_length_actions": judging.spearman(xs, share),
            "pearson_length_passed": judging.pearson(xs, passed),
        }
    result["length"] = length
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenarios", default="data/eval/case_scenarios.jsonl")
    parser.add_argument(
        "--systems", nargs="+", default=["ours", "claude", "claude_facts"], choices=["ours", *BASELINES, *GPT_SYSTEMS]
    )
    parser.add_argument("--judge-model", help="Judge (default: the configured chat model, Claude Sonnet 5.5).")
    parser.add_argument(
        "--judges", nargs="*",
        help="Several judges, majority vote (replaces --judge-model). No models: the chat model and other companies' models whose keys are set.",
    )
    parser.add_argument("--blind", action="store_true", help="Plain-text answers with no system names, neutral item ids, shuffled order.")
    parser.add_argument("--only", nargs="*", help="Scenario ids to run (default: all).")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument(
        "--from-report", nargs="+",
        help="Rescore answers saved in these reports instead of running the systems; a later report's systems win.",
    )
    parser.add_argument("--output-dir", default="data/eval/reports")
    args = parser.parse_args()

    settings = get_settings()
    old = [system for system in args.systems if system in GPT_SYSTEMS]
    if old and not args.from_report:
        parser.error(f"{', '.join(old)} ran on GPT, which is no longer used; rescore them with --from-report")
    args.judge_model = args.judge_model or settings.chat_model
    for model in [args.judge_model, *(args.judges or [])]:
        if model.startswith("gpt-"):
            parser.error(f"{model}: GPT is no longer used; judge with Claude (claude-...)")
    # OpenAI only embeds; every text call is Claude.
    embedder = OpenAI(api_key=settings.openai_api_key)
    client = llm.make_client(settings.anthropic_api_key)
    scenarios = [s for s in load_scenarios(Path(args.scenarios)) if not args.only or s["id"] in args.only]
    cache_dir = settings.processed_dir / "eval_cache"

    answers: dict[str, dict[str, str | None]] = {}
    runs: dict[str, dict] = {}
    if args.from_report:
        saved: dict[str, dict] = {}
        for path in args.from_report:
            for case in json.loads(Path(path).read_text(encoding="utf-8"))["cases"]:
                saved.setdefault(case["id"], {}).update(case)
        scenarios = [s for s in scenarios if s["id"] in saved]
        for system in args.systems:
            answers[system] = {s["id"]: saved[s["id"]][system]["answer"] for s in scenarios}
        runs = {s["id"]: {**saved[s["id"]]["ours_run"], "answer": answers.get("ours", {}).get(s["id"])} for s in scenarios if "ours_run" in saved[s["id"]]}
    elif "ours" in args.systems:
        runs = run_ours(settings, client, embedder, scenarios, args.workers)
        answers["ours"] = {scenario_id: shown(run) for scenario_id, run in runs.items()}
    for system in args.systems:
        if system in BASELINES and not args.from_report:
            answers[system] = run_baseline(settings, client, system, scenarios, cache_dir / "scenario_baselines.json")

    if args.judges is None:
        judges, missing_keys = [args.judge_model], []
    else:
        wanted, missing_keys = judging.default_judges([settings.chat_model]) if not args.judges else (args.judges, [])
        judges, missing = judging.usable(wanted)
        missing_keys = list(dict.fromkeys([*missing_keys, *missing]))
    for key_name in missing_keys:
        logging.warning("%s is not in .env: no judge from that company this run (add the key to use one).", key_name)

    items = [(s, answers[system][s["id"]]) for system in answers for s in scenarios if answers[system][s["id"]]]
    cache_name = "scenario_judgments_blind.json" if args.blind else "scenario_judgments.json"
    judged = {model: judge_all(model, items, cache_dir / cache_name, args.blind) for model in judges}

    report = {
        "model": settings.chat_model,
        "judge_model": judges[0] if len(judges) == 1 else "majority:" + ",".join(judges),
        "judges": judges,
        "judge_companies": sorted({judging.company(model) for model in judges}),
        "missing_judge_keys": missing_keys,
        "blind": args.blind,
        "today": TODAY,
        "scenarios_file": args.scenarios,
        "from_report": args.from_report,
        "summary": {},
        "cases": [],
    }
    rows = {system: [] for system in answers}
    by_judge_rows = {model: {system: [] for system in answers} for model in judges}
    judge_rows: list[dict] = []
    for scenario in scenarios:
        entry = {"id": scenario["id"], "domain": scenario["domain"], "issue": scenario["issue"], "message": scenario["message"]}
        for system in answers:
            answer = answers[system][scenario["id"]]
            per_judge = {}
            for model in judges:
                found, key = judged[model]
                per_judge[model] = found.get(key(scenario, answer)) if answer else None
            judgment = per_judge[judges[0]] if len(judges) == 1 else combine(scenario, per_judge)
            scored = score(scenario, answer, judgment)
            extra = {}
            if system == "ours":
                run = runs[scenario["id"]]
                extra = {"ask": ask_score(scenario, run["asked"]), "issue_recognized": run["issue"] == scenario["issue"]}
                entry["ours_run"] = {k: run.get(k) for k in ("issue", "asked", "facts", "status", "plan", "first_unverified", "unverified")}
            scored.update(extra)
            rows[system].append(scored)
            passed_by = {}
            for model in judges:
                alone = {**score(scenario, answer, per_judge[model]), **extra}
                by_judge_rows[model][system].append(alone)
                passed_by[model] = alone["passed"]
            if answer:
                judge_rows.append({
                    "system": system, "judges": per_judge, "passed_by": passed_by, "scored": scored,
                    "length": len(judging.plain(answer)),
                })
            entry[system] = {"answer": answer, **scored}
            if len(judges) > 1:
                entry[system]["judges"] = per_judge
        report["cases"].append(entry)
    report["summary"] = {system: summarize(system_rows) for system, system_rows in rows.items()}
    if len(judges) > 1:
        report["tie_rule"] = "a tie counts against the answer: action not found, wrong claim made"
        report["by_judge"] = {
            model: {system: summarize(system_rows) for system, system_rows in part.items()}
            for model, part in by_judge_rows.items()
        }
    report["judge_check"] = judge_report(judge_rows)

    output_path = write_report(
        report, report_path(args.output_dir, "scenarios"), show={"summary": report["summary"], "judge_check": report["judge_check"]}
    )
    logging.info("Wrote %s", output_path)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    main()
