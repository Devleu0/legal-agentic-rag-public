"""Ask our service the KLAC (대한법률구조공단) questions and have Claude grade each answer
against KLAC's own answer on a 1-6 rubric (6 = better than KLAC's answer).

The service runs in-process exactly as POST /query builds it (same settings, same
Claude client, Qdrant must be running). Each graded row is appended to the output
JSONL right away and the run resumes from it, so an interrupted run loses nothing.

Every Claude and OpenAI call is priced as it returns. Before each question the run
stops when the total has reached --stop-usd, or when the total plus the most any one
question has cost so far would pass --max-usd.

    python scripts\\grade_klac.py --limit 3            # measure cost on 3 questions
    python scripts\\grade_klac.py                      # all 300, resumes

Regrading only the questions an earlier run withheld or graded low (after a change):

    python scripts\\grade_klac.py --retry-from data\\eval\\klac\\grades\\klac_grades_20261107.jsonl ^
        --max-score 2 --output data\\eval\\klac\\grades\\klac_regrade_low.jsonl --max-usd 4.00 --stop-usd 3.60

The summary then also compares each regraded question with its earlier result.
"""

import argparse
import logging
import random
import sys
import time
from datetime import date
from pathlib import Path

from openai import OpenAI

from legal_agentic_rag import llm
from legal_agentic_rag.config import get_settings
from legal_agentic_rag.eval.cost import UsdMeter
from legal_agentic_rag.eval.klac import append_grade, build_orchestrator, compare, judge, read_grades, summarize, write_csv
from legal_agentic_rag.eval.runs import read_jsonl


def chatbot_text(result: dict) -> tuple[str, bool]:
    """The answer shown on screen, and whether the service answered (False: withheld)."""
    if result.get("status") == "ANSWERED" and result.get("answer"):
        return result["answer"], True
    reasons = " ".join(result.get("reasons") or [])
    return f"[보류] {result.get('message') or ''} {reasons}".strip(), False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", default="data/eval/klac/klac_human_eval_v1.jsonl")
    parser.add_argument("--output", default=f"data/eval/klac/grades/klac_grades_{date.today():%Y%m%d}.jsonl")
    parser.add_argument("--limit", type=int, help="Grade at most this many new questions.")
    parser.add_argument("--max-usd", type=float, default=5.00)
    parser.add_argument("--stop-usd", type=float, default=4.50)
    parser.add_argument("--judge-model", help="Default: the configured chat model.")
    parser.add_argument("--seed", type=int, default=20261107, help="Shuffle the questions with this seed (none: file order).")
    parser.add_argument("--ids", nargs="*", help="Only these question ids.")
    parser.add_argument("--retry-from", help="An earlier result: regrade only its withheld questions and those graded --max-score or lower.")
    parser.add_argument("--max-score", type=int, default=2)
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)

    settings = get_settings()
    client = llm.make_client(settings.anthropic_api_key)
    embedder = OpenAI(api_key=settings.openai_api_key)
    cost = UsdMeter(client, embedder)
    orchestrator = build_orchestrator(settings, client, embedder)
    judge_model = args.judge_model or settings.chat_model

    cases = read_jsonl(args.cases)
    earlier: dict[str, dict] = {}
    if args.retry_from:
        earlier = {
            row["question_id"]: row
            for row in read_jsonl(args.retry_from)
            if row["note"] == "보류" or (row["score"] is not None and row["score"] <= args.max_score)
        }
        cases = [case for case in cases if case["id"] in earlier]
    if args.ids:
        cases = [case for case in cases if case["id"] in set(args.ids)]
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    done = read_grades(out)
    done_ids = {row["question_id"] for row in done}
    # Earlier runs' spend counts toward the cap.
    prior_usd = max((row["cumulative_cost_usd"] for row in done), default=0.0)
    most_per_question = max((row.get("question_cost_usd", 0.0) for row in done), default=0.0)
    # The file is sorted by field; a fixed shuffle keeps a run stopped at the cost cap
    # representative of every field, and the same order on resume.
    order = list(cases)
    if args.seed is not None:
        random.Random(args.seed).shuffle(order)
    todo = [case for case in order if case["id"] not in done_ids][: args.limit]
    print(f"문항 {len(cases)}개 중 완료 {len(done_ids)}개, 이번에 {len(todo)}개. 이전 누적 ${prior_usd:.4f}")

    stop_reason = None
    for index, case in enumerate(todo, start=1):
        total = prior_usd + cost.usd
        if total >= args.stop_usd:
            stop_reason = f"누적 비용 ${total:.4f}가 중단 기준 ${args.stop_usd:.2f}에 도달"
            break
        if total + most_per_question > args.max_usd:
            stop_reason = f"다음 문항(최대 ${most_per_question:.4f})이 한도 ${args.max_usd:.2f}를 넘을 수 있음 (누적 ${total:.4f})"
            break
        before = cost.usd
        started = time.monotonic()
        try:
            result = orchestrator.query(case["question"])
            answer, answered = chatbot_text(result)
            grade = judge(client, judge_model, case, answer) if answered else {"reasoning": "", "score": None, "note": "보류"}
        except Exception as error:  # keep going; the row records the failure
            logging.warning("%s failed: %s", case["id"], error)
            answer, answered, result = f"[오류] {type(error).__name__}: {error}", False, {}
            grade = {"reasoning": "", "score": None, "note": "오류"}
        spent = cost.usd - before
        most_per_question = max(most_per_question, spent)
        row = {
            "question_id": case["id"],
            "group": case.get("group"),
            "question": case["question"],
            "ground_truth": case["klac_answer"],
            "chatbot_response": answer,
            "status": result.get("status"),
            "trust_score": result.get("trust_score"),
            "evaluation_reasoning": grade["reasoning"],
            "score": grade["score"],
            "note": grade["note"],
            "question_cost_usd": round(spent, 6),
            "cumulative_cost_usd": round(prior_usd + cost.usd, 6),
            "seconds": round(time.monotonic() - started, 1),
            # How the answer came about, so a low score can be traced without running the
            # question again (the first diagnosis re-ran 79 questions for $0.93).
            "interpretation": result.get("interpretation"),
            "reason_codes": [code.get("code") for code in (result.get("trust") or {}).get("reason_codes") or []],
            "sources": [
                {
                    "title": citation.get("document_title"),
                    "article": citation.get("article_number"),
                    "verified": citation.get("verified"),
                    "cited": citation.get("cited_in_answer"),
                }
                for citation in result.get("citations") or []
            ],
            "trajectory": result.get("trajectory"),
            "timings": result.get("timings"),
        }
        append_grade(out, row)
        done.append(row)
        print(
            f"[{len(done)}/{len(cases)}] {case['id']} {row['status']} 점수={row['score']} "
            f"문항 ${spent:.4f} 누적 ${row['cumulative_cost_usd']:.4f} ({row['seconds']}초)",
            flush=True,
        )

    write_csv(done, out.with_suffix(".csv"))
    summarize(done, len(cases), stop_reason, cost)
    if earlier:
        compare(earlier, done)
    return 0


if __name__ == "__main__":
    sys.exit(main())
