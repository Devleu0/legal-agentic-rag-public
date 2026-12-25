"""Grade held-out answers claim by claim against legal source texts (the method of the
2026-11-16 assessment report, docs/capstone/assessment-report-2026-11-16.md).

For each of the first N answerable questions of heldout_v1.jsonl, both answers in a
compare report (ours, and the model asked directly):
1. the judge model pulls out every legal claim the answer makes (EXTRACT_SYSTEM);
2. one set of source texts is gathered per question, common to both answers: the
   expected articles, the sources our answer cites with [n], and the articles either
   answer names that are in the data (compare.judge_records), as of the run date;
3. the judge classifies each claim from those texts alone, no search and no outside
   knowledge (CHECK_SYSTEM): correct, wrong or unverifiable; a claim that rests on a law
   or ruling missing from the texts is counted as a missing source.
A withheld answer has no claims and is counted apart. The reference answers are not
shown: the texts are the reference.

With --claims-from an earlier claims report, step 1 is skipped and the claims that report
pulled out are checked again, so a second judge's verdicts line up claim by claim with the
first one's (judge agreement, 2026-11-26, D-67).

The judge should be from a company that wrote none of the answers compared (2026-11-19:
solar-mini4, Upstage). Calls are cached (data/processed/eval_cache/claims.json), so a
rerun only pays for what changed.

    python scripts\\regrade_claims.py --compare data\\eval\\reports\\compare_X.json --judge-model solar-mini4 --max-cost-krw 1500
"""

import argparse
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from legal_agentic_rag import llm
from legal_agentic_rag.chunk_store import ChunkStore
from legal_agentic_rag.config import get_settings  # also loads .env
from legal_agentic_rag.eval.compare import blind, format_sources, judge_records
from legal_agentic_rag.eval.cost import CostCap
from legal_agentic_rag.eval.judging import json_object
from legal_agentic_rag.eval.runs import JsonCache, cache_key, read_jsonl, report_path, write_report
from legal_agentic_rag.graph import KnowledgeGraph

REPO = Path(__file__).resolve().parents[1]

VERDICTS = ("correct", "wrong", "unverifiable")
EXTRACT_SYSTEM = """당신은 한국 법률 답변에서 법적 주장을 뽑습니다.
법적 주장은 법령·판례의 내용, 요건, 예외, 기간, 금액, 법적 효과, 권리·의무, 기관의 권한처럼 참·거짓을 법으로 가릴 수 있는 진술입니다.
- 답변이 말한 내용을 바꾸거나 보태지 말고, 주장 하나를 한 문장으로 적으세요.
- 한 문장에 여러 주장이 있으면 나누세요. 같은 주장을 두 번 적지 마세요.
- 법적 사실이 없는 위로, 일반 조언, 면책 문구, "확인이 필요합니다" 같은 문장은 빼세요.
JSON으로만 답하세요: {"claims": ["주장 1", "주장 2", ...]}"""
CHECK_SYSTEM = """당신은 한국 법률 주장을 근거 원문과 대조합니다. 질문, 근거 원문, 번호 붙은 주장 목록이 주어집니다.
근거 원문만 보고 각 주장을 판정하세요. 검색하지 말고, 근거 원문에 없는 지식으로 판정하지 마세요.
- correct: 근거 원문이 주장을 뒷받침합니다.
- wrong: 근거 원문과 어긋납니다(조문 번호, 기간, 금액, 요건, 효과가 다름).
- unverifiable: 근거 원문만으로는 맞는지 틀린지 가릴 수 없습니다.
- missing_source: 주장이 기대는 법령·판례가 근거 원문에 아예 없으면 true입니다(이때 verdict는 unverifiable).
- source: 판정에 쓴 근거 번호(없으면 null).
모든 주장에 하나씩, JSON으로만 답하세요:
{"verdicts": [{"n": 1, "verdict": "correct", "source": 2, "missing_source": false, "reason": "한 문장"}, ...]}"""


def ask_object(client, model: str, system: str, user: str, cache: JsonCache, field: str) -> list | None:
    """The list under `field` in the judge's JSON reply, cached; None after three tries."""
    key = cache_key(model, system, user)
    cached = cache.get(key)
    if cached is not None:
        return cached
    for _ in range(3):
        try:
            data = json_object(llm.ask(client, model, user, system, effort="low"))
        except llm.Refused:
            return None
        if data is not None and isinstance(data.get(field), list):
            cache.put(key, data[field])
            return data[field]
    return None


def extract(client, model, question, answer, cache) -> list[str] | None:
    claims = ask_object(client, model, EXTRACT_SYSTEM, f"질문:\n{question}\n\n답변:\n{answer}", cache, "claims")
    return None if claims is None else [str(c).strip() for c in claims if str(c).strip()]


def check(client, model, question, sources, claims, cache) -> list[dict] | None:
    if not claims:
        return []
    numbered = "\n".join(f"{n}. {claim}" for n, claim in enumerate(claims, start=1))
    user = f"질문:\n{question}\n\n근거 원문:\n{sources or '(없음)'}\n\n주장:\n{numbered}"
    verdicts = ask_object(client, model, CHECK_SYSTEM, user, cache, "verdicts")
    if verdicts is None:
        return None
    by_n = {int(v.get("n", 0)): v for v in verdicts if isinstance(v, dict) and str(v.get("n", "")).isdigit()}
    rows = []
    for n, claim in enumerate(claims, start=1):
        v = by_n.get(n, {})
        verdict = v.get("verdict") if v.get("verdict") in VERDICTS else "unverifiable"
        rows.append(
            {
                "claim": claim,
                "verdict": verdict,
                "missing_source": bool(v.get("missing_source")) and verdict == "unverifiable",
                "source": v.get("source"),
                "reason": v.get("reason", "") if v else "판정 누락",
            }
        )
    return rows


def summarize(answers: list[dict]) -> dict:
    graded = [a for a in answers if a["claims"] is not None]
    claims = [c for a in graded for c in a["claims"]]
    count = {verdict: sum(c["verdict"] == verdict for c in claims) for verdict in VERDICTS}
    total = len(claims)
    upper = count["correct"] + count["unverifiable"]
    return {
        "answers": len(answers),
        "withheld": sum(a["withheld"] for a in answers),
        "failed": sum(a["claims"] is None and not a["withheld"] for a in answers),
        "claims": total,
        **count,
        "missing_sources": sum(c["missing_source"] for c in claims),
        "correct_rate": round(count["correct"] / total, 4) if total else None,
        "upper_bound_if_all_unverifiable_are_correct": f"{upper}/{total} ({upper / total:.1%})" if total else None,
        "wrong_per_answer": round(count["wrong"] / len(graded), 3) if graded else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", required=True, help="A compare_baselines report on heldout_v1 with ours and one baseline.")
    parser.add_argument("--eval-set", default="data/eval/heldout_v1.jsonl")
    parser.add_argument("--n", type=int, default=30, help="The first N answerable questions (the 11-16 report used 30).")
    # solar-pro4 caught more wrong claims than solar-mini4 (2026-11-19, docs/decisions.md D-53).
    parser.add_argument("--judge-model", default="solar-pro4")
    parser.add_argument("--max-cost-krw", type=float, default=2000)
    parser.add_argument("--output", help="Default: data/eval/reports/claims_<answer model>_<time>.json")
    parser.add_argument("--claims-from", help="A claims report on the same compare report: check its claims instead of pulling out new ones.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    settings = get_settings()
    compare = json.loads(Path(args.compare).read_text(encoding="utf-8"))
    ours_report = json.loads(Path(compare["ours_report"]).read_text(encoding="utf-8"))
    source_ids = {row["id"]: row.get("answer_source_ids") for row in ours_report["cases"]}
    rows = read_jsonl(args.eval_set)
    wanted = [r for r in rows if str(r["answerable"]) == "True"][: args.n]
    by_id = {c["id"]: c for c in compare["cases"]}
    systems = [name for name in by_id[wanted[0]["id"]] if isinstance(by_id[wanted[0]["id"]][name], dict)]
    answer_model = (ours_report.get("models") or {}).get("answer") or compare.get("model")
    logging.info("answers: %s (%s), judge: %s, systems: %s", answer_model, args.compare, args.judge_model, systems)
    if answer_model and args.judge_model.split("-")[0] == answer_model.split("-")[0]:
        logging.warning("The judge %s is from the same company as the answers' model %s", args.judge_model, answer_model)

    graph = KnowledgeGraph.load(settings.graph_path)
    chunk_store = ChunkStore(settings.chunk_store_path, settings.article_dates_path)
    client = llm.client_for(args.judge_model)
    cost = CostCap(client, None, args.max_cost_krw)
    # Written after every reply, so a run stopped at the cost cap keeps what it paid for.
    cache = JsonCache(settings.processed_dir / "eval_cache" / "claims.json", save_every=1)

    def gather(case: dict) -> str:
        entry = by_id[case["id"]]
        records = []
        for system in systems:
            scored = entry[system]
            if scored.get("answer") and not scored.get("abstained"):
                records += judge_records(
                    case, scored.get("mentions", []), graph, chunk_store, scored["answer"], source_ids.get(case["id"]) if system == "ours" else None
                )
        return format_sources(records)

    # The chunk store's SQLite connection belongs to this thread: gather here, call in the pool.
    texts = {case["id"]: gather(case) for case in wanted}
    earlier = None
    if args.claims_from:
        earlier_report = json.loads(Path(args.claims_from).read_text(encoding="utf-8"))
        if earlier_report["compare_report"] != args.compare:
            raise SystemExit(f"{args.claims_from} graded {earlier_report['compare_report']}, not {args.compare}")
        earlier = {c["id"]: c["systems"] for c in earlier_report["cases"]}

    def grade(case: dict) -> dict:
        entry = by_id[case["id"]]
        sources = texts[case["id"]]
        result = {"id": case["id"], "question": case["question"], "sources": sources.count("[근거 "), "systems": {}}
        for system in systems:
            scored = entry[system]
            withheld = not scored.get("answer") or bool(scored.get("abstained"))
            claims = None
            if not withheld:
                if earlier is not None:
                    before = earlier[case["id"]][system]["claims"]
                    extracted = None if before is None else [c["claim"] for c in before]
                else:
                    extracted = extract(client, args.judge_model, case["question"], blind(scored["answer"]), cache)
                claims = None if extracted is None else check(client, args.judge_model, case["question"], sources, extracted, cache)
            result["systems"][system] = {"withheld": withheld, "claims": claims}
        logging.info("%s done", case["id"])
        return result

    with ThreadPoolExecutor(4) as pool:
        graded = list(pool.map(grade, wanted))

    report = {
        "evaluation": "heldout answer claims against legal source texts",
        "compare_report": args.compare,
        "answer_model": answer_model,
        "judge_model": args.judge_model,
        "questions": len(graded),
        "as_of": datetime.now().date().isoformat(),
        "cost_krw": round(cost.krw),
        "judge_calls": cost.calls,
        "claims_from": args.claims_from,
        "summary": {system: summarize([g["systems"][system] for g in graded]) for system in systems},
        "caveats": [
            "Claims are nested within the answers and are not independent observations.",
            "Automated classifications by one judge model, not confirmed by human legal review.",
        ],
        "cases": graded,
    }
    out = Path(args.output) if args.output else report_path(REPO / "data/eval/reports", f"claims_{answer_model}")
    write_report(report, out, show=report["summary"])
    print(f"cost {report['cost_krw']} KRW over {report['judge_calls']} calls -> {out}")


if __name__ == "__main__":
    main()
