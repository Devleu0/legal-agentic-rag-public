"""Diagnosis and next steps for a case, worked out in code from the facts.

The answer model, given only the articles it found, explained the law and stopped:
it rarely told people to file with the labor office, ask for a payment order or apply
for a lease registration order, because those steps are not in the article text. And
it mixed up requirements: "서면 통지는 근속 3개월 이상일 때" (제27조 has no such
condition). So each issue has rules written by hand (rule in its module in issues/):
which requirement the facts meet, what to do next, by when, and on what basis.

A rule only applies what the facts say. A fact the person does not know ("모르겠어요")
turns a finding into a condition ("5명 이상이라면 …"). The diagnosis is passed to the
answer model as settled ("판단(규칙): …"), and the steps are shown as a list on screen.
"""

import json
import logging
from typing import Any

from legal_agentic_rag import llm
from legal_agentic_rag.issues import MODULES

# Defined with the issue modules, which build plans from them; imported here as before.
from legal_agentic_rag.issues.common import (  # noqa: F401
    LABOR_OFFICE,
    RULE_PREFIX,
    SMALL_CLAIM_LIMIT,
    UNKNOWN,
    Facts,
    Plan,
    Step,
    money_steps,
)

logger = logging.getLogger(__name__)


CHECK_PROMPT = """아래 답변이 번호 붙은 판단 중 어느 것과 정반대로 말하는지 찾아 JSON으로만 답하세요: {"contradicted": [번호, ...]}
- 답변이 그 판단과 반대되는 결론을 분명히 말할 때만 넣으세요. 예: 판단은 "해고 예고는 4명 이하 사업장에도 적용"인데 답변은 "4명 이하라 해고 예고 규정이 적용되지 않는다".
- 판단을 언급하지 않았거나 덜 자세히 말한 것은 넣지 마세요."""


def contradicted_rules(answer: str, facts: list[str], client: Any, model: str) -> list[str]:
    """The rule lines among facts that the answer states the opposite of. Told that
    notice of dismissal applies in a four-person workplace, the answer model still
    wrote that it does not. [] when there are no rule lines or on any failure."""
    rules = [line.removeprefix(RULE_PREFIX) for line in facts if line.startswith(RULE_PREFIX)]
    if not rules or not answer:
        return []
    listing = "\n".join(f"{number}. {rule}" for number, rule in enumerate(rules, start=1))
    try:
        data = json.loads(llm.ask_json(client, model, f"[판단]\n{listing}\n\n[답변]\n{answer}", CHECK_PROMPT))
    except Exception as error:
        logger.warning("Rule check failed: %s", type(error).__name__)
        return []
    # {"contradicted": null} or a bare number raised here, after the answer was paid for.
    numbers = data.get("contradicted") if isinstance(data, dict) else None
    if not isinstance(numbers, list):
        return []
    return [rules[n - 1] for n in numbers if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= len(rules)]


def make_plan(issue_id: str, facts: dict[str, str], message: str = "", today: str | None = None) -> Plan:
    from legal_agentic_rag.pushback import pushbacks

    rules = RULES.get(issue_id)
    if not rules:
        return Plan()
    f = Facts(facts, message, today)
    plan = rules(f)
    plan.pushbacks = pushbacks(issue_id, f)
    return plan


RULES = {module.ISSUE.id: module.rule for module in MODULES}
