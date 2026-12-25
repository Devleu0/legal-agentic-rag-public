"""What a resident in one of the cases is helped with besides the answer: questions to
ask next.

The questions the answer offered were built from the articles found ("주택임대차보호법
제3조의3의 내용은 무엇인가요?", citations.suggested_questions), which a person who does
not know the law would not ask. These are written by hand per case (FOLLOW_UPS in each
module in issues/), the way a person goes on. They are questions only and state no law.

Each must stay in its case when sent: it names none of the case keywords
(case.ISSUES), so it is answered with the facts already given rather than opening a
new case that asks them again (tests/test_guide.py). Each also carries its subject
("밀린 월급", "임차권등기명령") and asks what an article answers: a follow-up is
searched on its own words, and "진정은 어떻게 내나요?" alone, a procedure the labour
ministry describes rather than a statute, was withheld (live test of 2026-11-12).
"""

from typing import Any

from legal_agentic_rag.issues import MODULES

FOLLOW_UPS: dict[str, tuple[str, ...]] = {module.ISSUE.id: module.FOLLOW_UPS for module in MODULES}


def guide(issue_id: str | None) -> dict[str, Any] | None:
    """The help for a case beside its answer; None outside the cases."""
    if issue_id not in FOLLOW_UPS:
        return None
    return {"issue": issue_id, "follow_ups": list(FOLLOW_UPS[issue_id])}
