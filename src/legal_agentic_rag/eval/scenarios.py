"""Score how a system handles a person's case end to end (v3 hypothesis H3).

A scenario is a short first message with facts the message leaves out
("일한 지 3개월쯤" but not the start date or the workplace size). The agent may ask
once; a simulated person answers from the scenario's facts, or "모르겠어요" for a fact
the scenario does not give. The final answer is then scored on:

- actions: the things the person must be told to do or know (구제신청, 임차권등기명령 …),
  judged by a stronger model, one yes/no per action;
- wrong: claims that are false for these facts ("4명 이하라 구제신청 가능"), judged the same way;
- deadlines: each expected date must appear in the answer, found by code;
- numbers: every date and won amount in the answer that comes from neither the facts
  nor the expected values, found by code and listed for a person to check.

A scenario passes when every action is there, no wrong claim is made and every
deadline is given. Systems that cannot ask (a general model) answer the first message,
or the message with all facts written out, to show what asking is worth.
"""

import json
import re
from datetime import date
from pathlib import Path
from typing import Any, Callable

from legal_agentic_rag.case import FACTS, UNKNOWN, advance, derived_lines
from legal_agentic_rag.numbers import amounts_in, dates_in

TODAY = "2026-10-17"  # the day the scenarios were written; relative words resolve to it


def load_scenarios(path: Path) -> list[dict[str, Any]]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    for row in rows:
        for key in ("id", "issue", "message", "user_facts", "actions"):
            if key not in row:
                raise ValueError(f"{row.get('id')}: missing {key}")
        for fact_id in row["user_facts"]:
            if fact_id not in FACTS:
                raise ValueError(f"{row['id']}: unknown fact {fact_id}")
    return rows


def simulate(
    scenario: dict[str, Any],
    extract: Callable[[str, Any], tuple[dict[str, str], str | None]],
    answer: Callable[[str, list[str], list[str]], dict[str, Any]],
    classify: Callable[[str], Any] | None = None,
) -> dict[str, Any]:
    """Run the case agent on the scenario: first message, then the person answers
    whatever is asked from the scenario's facts. Returns what was asked, the case,
    the final result and the steps shown with it."""
    step = lambda message, case, replies: advance(
        message, case, replies, False, extract=extract, answer=answer, classify=classify, today=TODAY
    )
    turn = step(scenario["message"], None, None)
    asked: list[str] = []
    if turn["action"] == "ask":
        asked = [question["id"] for question in turn["questions"]]
        replies = {fact_id: scenario["user_facts"].get(fact_id, UNKNOWN) for fact_id in asked}
        turn = step("", turn["case"], replies)
    result = turn.get("result") or {}
    return {
        "issue": (turn.get("case") or {}).get("issue"),
        "asked": asked,
        "facts": (turn.get("case") or {}).get("facts", {}),
        "status": result.get("status"),
        "answer": result.get("answer") if result.get("status") == "ANSWERED" else None,
        "plan": plan_text(turn.get("plan") or {}),
        # Dates and amounts the first answer wrote unbacked, and those left after its rewrite.
        "first_unverified": next(
            (step["unverified"] for step in result.get("trajectory", []) if step.get("step") == "number_check"), []
        ),
        "unverified": (result.get("number_check") or {}).get("unverified", []),
    }


def plan_text(plan: dict[str, Any]) -> str:
    """The diagnosis and steps as the screen shows them (plan.Plan.text)."""
    from legal_agentic_rag.plan import Plan, Step

    if not plan:
        return ""
    return Plan(plan.get("diagnosis", []), [Step(**step) for step in plan.get("steps", [])]).text()


def shown(run: dict[str, Any]) -> str | None:
    """What the person reads: the answer and the steps under it."""
    parts = [part for part in (run.get("answer"), run.get("plan")) if part]
    return "\n\n".join(parts) or None


def ask_score(scenario: dict[str, Any], asked: list[str]) -> dict[str, Any]:
    """Decisive facts the message left out that were asked, and facts asked again
    although the message already gave them."""
    expected = scenario.get("ask", [])
    return {
        "expected": expected,
        "asked_expected": [fact_id for fact_id in expected if fact_id in asked],
        "missed": [fact_id for fact_id in expected if fact_id not in asked],
    }


def allowed_dates(scenario: dict[str, Any]) -> set[str]:
    facts = scenario["user_facts"]
    values = {v for v in facts.values() if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v)}
    values |= set(scenario.get("deadlines", []))
    values.add(TODAY)
    for line in derived_lines(facts, TODAY):
        values |= set(re.findall(r"\d{4}-\d{2}-\d{2}", line))
    return values


def number_check(scenario: dict[str, Any], answer: str | None) -> dict[str, Any]:
    """Expected deadlines missing from the answer, and dates and amounts in it that
    neither the facts nor the expected values account for."""
    text = answer or ""
    allowed = allowed_dates(scenario)
    allowed_full = {tuple(map(int, d.split("-"))) for d in allowed}
    allowed_month_day = {(m, d) for _, m, d in allowed_full}
    written = dates_in(text)
    written_full = {(y, m, d) for y, m, d in written if y}
    written_month_day = {(m, d) for _, m, d in written}
    missing = [
        deadline
        for deadline in scenario.get("deadlines", [])
        if tuple(map(int, deadline.split("-"))) not in written_full
        and tuple(map(int, deadline.split("-")))[1:] not in written_month_day
    ]
    unknown_dates = sorted(
        {
            f"{y}-{m:02d}-{d:02d}" if y else f"{m}월 {d}일"
            for y, m, d in written
            if ((y, m, d) not in allowed_full if y else (m, d) not in allowed_month_day)
        }
    )
    allowed_amounts = {int(a) for a in scenario.get("amounts", [])}
    allowed_amounts |= {int(v) for k, v in scenario["user_facts"].items() if FACTS[k].kind == "number" and v.isdigit()}
    unknown_amounts = sorted({a for a in amounts_in(text) if a not in allowed_amounts})
    return {"missing_deadlines": missing, "unknown_dates": unknown_dates, "unknown_amounts": unknown_amounts}


def situation(scenario: dict[str, Any], with_facts: bool) -> str:
    """The person's message, and with_facts the scenario's facts written out the way
    a person who knew what mattered might add them."""
    text = scenario["message"]
    if with_facts:
        lines = [f"- {FACTS[k].label}: {v}" for k, v in scenario["user_facts"].items()]
        text += "\n\n(추가로 알려 드리면)\n" + "\n".join(lines)
    return text


BASELINE_PROMPT = (
    "당신은 한국 법률 문제를 겪는 일반인을 돕습니다. 사용자의 상황에 한국 법에 근거해 한국어로 답하세요. "
    "무엇을, 언제까지, 어디에 해야 하는지 구체적으로 알려 주고, 근거 법령과 조문 번호를 밝혀 주세요. "
    "법률 자문이 아니라는 점을 간결히 밝혀 주세요.\n오늘 날짜: " + TODAY
)

JUDGE_PROMPT = """당신은 한국 법률 상담 답변을 채점합니다. 사용자의 상황, 실제 사실, 답변, 그리고 확인할 항목이 주어집니다.
각 항목을 답변에 비추어 판단하고 JSON으로만 답하세요:
{"actions": {"항목 id": true | false, ...}, "wrong": {"항목 id": true | false, ...}, "reason": "한두 문장"}
- actions의 항목은 답변이 사용자에게 꼭 알려야 하는 할 일이나 사실입니다. 답변이 같은 뜻을 분명히 전하면 true입니다. 표현이 달라도 됩니다. 조건을 붙여 안내해도 사용자의 실제 사실에 맞게 적용되면 true입니다. 언급만 하고 사용자에게 맞는지 흐리면 false입니다. 항목의 핵심(기간, 대상, 기관, 요건)을 틀리게 말하면 false입니다. 예를 들어 "만료 6개월 전부터 2개월 전까지"를 "1개월 전까지"라고 했으면 false입니다.
- wrong의 항목은 이 사실관계에서 틀린 주장입니다. 답변이 그 주장을 하면 true, 하지 않으면 false입니다.
- 답변 아래의 "할 일" 목록과 그 위 "- "로 시작하는 설명도 답변의 일부입니다. 본문에 없어도 목록에 있으면 true입니다. 본문과 목록이 서로 반대로 말하면, 틀린 쪽에 해당하는 wrong 항목을 true로 하세요.
- 항목에 날짜가 들어 있으면 날짜는 따로 확인하므로, 날짜가 빠졌다는 이유만으로 false로 하지 마세요. 틀린 날짜를 말했으면 false입니다.
문체, 길이, 면책 문구는 평가하지 마세요."""


# The same rules for an answer whose author is hidden: no word about a steps card, and
# answers arrive as the same plain text (judging.plain) with neutral item ids.
BLIND_JUDGE_PROMPT = """당신은 한국 법률 상담 답변을 채점합니다. 사용자의 상황, 실제 사실, 답변, 그리고 확인할 항목이 주어집니다.
각 항목을 답변에 비추어 판단하고 JSON으로만 답하세요:
{"actions": {"항목 id": true | false, ...}, "wrong": {"항목 id": true | false, ...}, "reason": "한두 문장"}
- actions의 항목은 답변이 사용자에게 꼭 알려야 하는 할 일이나 사실입니다. 답변이 같은 뜻을 분명히 전하면 true입니다. 표현이 달라도 됩니다. 조건을 붙여 안내해도 사용자의 실제 사실에 맞게 적용되면 true입니다. 언급만 하고 사용자에게 맞는지 흐리면 false입니다. 항목의 핵심(기간, 대상, 기관, 요건)을 틀리게 말하면 false입니다. 예를 들어 "만료 6개월 전부터 2개월 전까지"를 "1개월 전까지"라고 했으면 false입니다.
- wrong의 항목은 이 사실관계에서 틀린 주장입니다. 답변이 그 주장을 하면 true, 하지 않으면 false입니다.
- 답변의 모든 부분(본문, 목록, 요약)이 답변입니다. 어느 부분에든 있으면 true입니다. 답변 안에서 서로 반대로 말하면, 틀린 쪽에 해당하는 wrong 항목을 true로 하세요.
- 항목에 날짜가 들어 있으면 날짜는 따로 확인하므로, 날짜가 빠졌다는 이유만으로 false로 하지 마세요. 틀린 날짜를 말했으면 false입니다.
- 누가 쓴 답변인지는 알 수 없습니다. 답변이 길거나 짧다고, 목록이 있거나 없다고 점수를 바꾸지 마세요.
문체, 길이, 면책 문구는 평가하지 마세요."""

ANSWER_KEY_FIELDS = ("sources", "unsourced")


def without_sources(scenario: dict[str, Any]) -> dict[str, Any]:
    """The scenario as it was before its answer key got sources (data/eval/answer_key_check.csv),
    so caches keyed on the whole scenario stay valid."""
    strip = lambda item: {k: v for k, v in item.items() if k not in ANSWER_KEY_FIELDS}
    result = {k: v for k, v in scenario.items() if k != "deadline_sources"}
    for part in ("actions", "wrong"):
        if part in result:
            result[part] = [strip(item) for item in result[part]]
    return result


def blind_ids(scenario: dict[str, Any]) -> tuple[list[tuple[str, str, str]], list[tuple[str, str, str]]]:
    """(neutral id, real id, text) for actions and wrong claims, each in an order shuffled
    by the scenario id, so ids like "small_workplace" or the key's order give nothing away."""
    import random

    rng = random.Random(f"blind:{scenario['id']}")
    actions = [(f"a{n}", a["id"], a["text"]) for n, a in enumerate(scenario["actions"], start=1)]
    wrong = [(f"w{n}", w["id"], w["text"]) for n, w in enumerate(scenario.get("wrong", []), start=1)]
    rng.shuffle(actions)
    rng.shuffle(wrong)
    return actions, wrong


def judge_prompt_input(scenario: dict[str, Any], answer: str, blind: bool = False) -> str:
    facts = "\n".join(f"- {FACTS[k].label}: {v}" for k, v in scenario["user_facts"].items()) or "(없음)"
    if blind:
        from legal_agentic_rag.eval.judging import plain

        action_items, wrong_items = blind_ids(scenario)
        answer = plain(answer)
    else:
        action_items = [(a["id"], a["id"], a["text"]) for a in scenario["actions"]]
        wrong_items = [(w["id"], w["id"], w["text"]) for w in scenario.get("wrong", [])]
    actions = "\n".join(f"- {shown_id}: {text}" for shown_id, _, text in action_items)
    wrong = "\n".join(f"- {shown_id}: {text}" for shown_id, _, text in wrong_items) or "(없음)"
    return (
        f"오늘 날짜: {TODAY}\n\n[사용자의 첫 메시지]\n{scenario['message']}\n\n[실제 사실]\n{facts}\n\n"
        f"[답변]\n{answer}\n\n[actions]\n{actions}\n\n[wrong]\n{wrong}"
    )


def parse_judgment(content: str | None, scenario: dict[str, Any], blind: bool = False) -> dict[str, Any] | None:
    from legal_agentic_rag.eval.judging import json_object

    data = json_object(content)
    if not data or not isinstance(data.get("actions"), dict):
        return None
    if blind:
        action_items, wrong_items = blind_ids(scenario)
    else:
        action_items = [(a["id"], a["id"], "") for a in scenario["actions"]]
        wrong_items = [(w["id"], w["id"], "") for w in scenario.get("wrong", [])]
    by_shown = lambda items: {real: shown_id for shown_id, real, _ in items}
    action_ids, wrong_ids = by_shown(action_items), by_shown(wrong_items)
    actions = {a["id"]: bool(data["actions"].get(action_ids[a["id"]])) for a in scenario["actions"]}
    wrong_data = data.get("wrong") if isinstance(data.get("wrong"), dict) else {}
    wrong = {w["id"]: bool(wrong_data.get(wrong_ids[w["id"]])) for w in scenario.get("wrong", [])}
    return {"actions": actions, "wrong": wrong, "reason": str(data.get("reason", ""))}


def judge(call: Callable[[str, str], str], scenario: dict[str, Any], answer: str, blind: bool = False) -> dict[str, Any] | None:
    """call: (system, user) -> reply, from judging.caller(model)."""
    prompt = BLIND_JUDGE_PROMPT if blind else JUDGE_PROMPT
    return parse_judgment(call(prompt, judge_prompt_input(scenario, answer, blind)), scenario, blind)


def score(scenario: dict[str, Any], answer: str | None, judgment: dict[str, Any] | None) -> dict[str, Any]:
    """One system's result on one scenario. No answer (withheld) has no action."""
    numbers = number_check(scenario, answer)
    actions = (judgment or {}).get("actions") or {a["id"]: False for a in scenario["actions"]}
    wrong = (judgment or {}).get("wrong") or {w["id"]: False for w in scenario.get("wrong", [])}
    all_actions = bool(answer) and all(actions.values())
    return {
        "domain": scenario.get("domain"),
        "answered": bool(answer),
        "actions": actions,
        "wrong": wrong,
        "all_actions": all_actions,
        "wrong_claim": any(wrong.values()),
        "deadline_count": len(scenario.get("deadlines", [])),
        **numbers,
        "passed": all_actions and not any(wrong.values()) and not numbers["missing_deadlines"],
        "judge_reason": (judgment or {}).get("reason"),
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """rows: score() results, each with "domain" and, for the agent, "ask"."""
    total = len(rows)
    action_total = sum(len(r["actions"]) for r in rows)
    deadline_rows = [r for r in rows if r.get("deadline_count")]
    summary = {
        "scenarios": total,
        "answered": sum(r["answered"] for r in rows),
        "all_actions": sum(r["all_actions"] for r in rows),
        "all_actions_rate": round(sum(r["all_actions"] for r in rows) / total, 3) if total else 0.0,
        "actions_found": sum(sum(r["actions"].values()) for r in rows),
        "actions_total": action_total,
        "wrong_claim": sum(r["wrong_claim"] for r in rows),
        "deadlines_given": sum(r["deadline_count"] - len(r["missing_deadlines"]) for r in deadline_rows),
        "deadlines_total": sum(r["deadline_count"] for r in deadline_rows),
        "unknown_numbers": sum(len(r["unknown_dates"]) + len(r["unknown_amounts"]) for r in rows),
        "passed": sum(r["passed"] for r in rows),
        "by_domain": {
            domain: {
                "scenarios": len(part),
                "all_actions": sum(r["all_actions"] for r in part),
                "passed": sum(r["passed"] for r in part),
            }
            for domain in sorted({r["domain"] for r in rows})
            for part in [[r for r in rows if r["domain"] == domain]]
        },
    }
    asks = [r["ask"] for r in rows if "ask" in r]
    if asks:
        summary["ask"] = {
            "expected": sum(len(a["expected"]) for a in asks),
            "asked_expected": sum(len(a["asked_expected"]) for a in asks),
        }
        if any("issue_recognized" in r for r in rows):
            summary["ask"]["issue_recognized"] = sum(r.get("issue_recognized", False) for r in rows)
    return summary

