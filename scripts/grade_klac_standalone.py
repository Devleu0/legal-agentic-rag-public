"""Ask a Claude model the KLAC questions directly (no search, no source check) and grade
each answer with the same judge and rubric as scripts/grade_klac.py, so the scores can
be compared with our service's on the same questions.

The prompt is "프롬프트 1" of the KLAC-vs-Claude prompt design (kept outside the repo;
summarized in docs/updates/klac-model-comparison-2026-11-12.md): the model gets
today's date, is asked to cite laws and cases, to write "확인 필요" instead of an
article number it is unsure of, and may withhold with "[보류]" as our service does.
A withheld answer is not graded, as with our service.

The judge is klac.judge (klac.JUDGE_SYSTEM unchanged, the configured chat model at low
effort). Results are appended to --output and the run resumes from it. Before each
question the run stops when the total plus the most any one question has cost so far
(times the number of workers) would pass --max-usd.

    python scripts\\grade_klac_standalone.py --model claude-sonnet-5-5 --ids-file ids.txt --limit 2
"""

import argparse
import logging
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from legal_agentic_rag import llm
from legal_agentic_rag.config import get_settings
from legal_agentic_rag.eval.cost import UsdMeter
from legal_agentic_rag.eval.klac import append_grade, judge, read_grades, summarize, write_csv
from legal_agentic_rag.eval.runs import read_jsonl

SYSTEM = """당신은 한국 법률 문제를 겪는 일반인을 돕는 상담 도우미입니다. 오늘 날짜는 {today}입니다.
- 사용자의 상황에 현행 한국 법에 근거해 한국어로 답하세요.
- 결론을 먼저 말하고, 그 결론의 근거가 되는 법령 이름과 조문 번호, 판례라면 법원·선고일·사건번호를 밝히세요.
- 확실히 기억하지 못하는 조문 번호나 사건번호는 쓰지 말고, "확인 필요"라고 적으세요.
- 사용자가 다음에 무엇을, 어디에, 언제까지 해야 하는지 알려 주세요.
- 확실한 법적 근거를 댈 수 없거나 사실관계가 더 필요하면, 첫 줄에 "[보류]"라고만 쓰고 다음 줄에 이유와 필요한 정보를 짧게 적으세요.
- 법률 자문이 아니라는 점을 한 문장으로 밝히세요."""


def withheld(text: str) -> bool:
    return text.lstrip(" *#>`\"'\n").startswith("[보류]")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--effort", help="Default: the service's ANSWER_EFFORT.")
    parser.add_argument("--cases", default="data/eval/klac/klac_human_eval_v1.jsonl")
    parser.add_argument("--ids-file", required=True, help="Question ids in order, one per line.")
    parser.add_argument("--output", required=True)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--max-usd", type=float, required=True)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--web", action="store_true", help="Give the model Claude's web search tool (llm.WEB_SEARCH_TOOL, up to 3 searches).")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)

    settings = get_settings()
    effort = args.effort or settings.answer_effort
    client = llm.make_client(settings.anthropic_api_key)
    # Each call is priced in the thread that made it, so a question's cost is its own.
    spend = UsdMeter(client)
    system = SYSTEM.format(today=f"{date.today():%Y년 %m월 %d일}")

    cases = {c["id"]: c for c in read_jsonl(args.cases)}
    ids = [line.strip() for line in Path(args.ids_file).read_text(encoding="utf-8").splitlines() if line.strip()]
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    done = read_grades(out)
    done_ids = {row["question_id"] for row in done}
    prior_usd = max((row["cumulative_cost_usd"] for row in done), default=0.0)
    state = {"most": max((row["question_cost_usd"] for row in done), default=0.0), "stop": None}
    todo = [cases[i] for i in ids if i not in done_ids][: args.limit]
    print(f"{args.model} effort={effort}: {len(ids)}문항 중 완료 {len(done_ids)}, 이번 {len(todo)}. 이전 누적 ${prior_usd:.4f}")
    lock = threading.Lock()

    def run(case):
        with lock:
            total = prior_usd + spend.usd
            # Every worker may be mid-question; leave room for all of them.
            if state["stop"] or total + max(state["most"], 0.05) * args.workers > args.max_usd:
                state["stop"] = state["stop"] or f"한도 ${args.max_usd:.2f} 근접 (누적 ${total:.4f})"
                return
        spend.local.usd = 0.0
        started = time.monotonic()
        try:
            tools = [llm.WEB_SEARCH_TOOL] if args.web else None
            answer = llm.ask(client, args.model, case["question"], system, effort=effort, tools=tools)
            answered = not withheld(answer)
            grade = {"reasoning": "", "score": None, "note": "보류"}
            # The judge sometimes writes JSON with an unescaped quote; ask again rather
            # than lose an answer that was already paid for.
            for attempt in range(3) if answered else ():
                try:
                    grade = judge(client, settings.chat_model, case, answer)
                    break
                except ValueError as error:  # json.JSONDecodeError is a ValueError
                    if attempt == 2:
                        raise
                    logging.warning("%s judge retry: %s", case["id"], error)
        except Exception as error:
            logging.warning("%s failed: %s", case["id"], error)
            answer = locals().get("answer") or f"[오류] {type(error).__name__}: {error}"
            answered = False
            grade = {"reasoning": "", "score": None, "note": "오류"}
        with lock:
            state["most"] = max(state["most"], spend.local.usd)
            row = {
                "question_id": case["id"],
                "group": case.get("group"),
                "question": case["question"],
                "ground_truth": case["klac_answer"],
                "chatbot_response": answer,
                "status": "ANSWERED" if answered else ("ERROR" if grade["note"] == "오류" else "WITHHELD"),
                "model": args.model,
                "effort": effort,
                "evaluation_reasoning": grade["reasoning"],
                "score": grade["score"],
                "note": grade["note"],
                "question_cost_usd": round(spend.local.usd, 6),
                "cumulative_cost_usd": round(prior_usd + spend.usd, 6),
                "seconds": round(time.monotonic() - started, 1),
            }
            append_grade(out, row)
            done.append(row)
            print(f"[{len(done)}/{len(ids)}] {case['id']} {row['status']} 점수={row['score']} "
                  f"문항 ${row['question_cost_usd']:.4f} 누적 ${row['cumulative_cost_usd']:.4f} ({row['seconds']}초)", flush=True)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(run, todo))

    write_csv(done, out.with_suffix(".csv"))
    summarize(done, len(ids), state["stop"], spend)
    return 0


if __name__ == "__main__":
    sys.exit(main())
