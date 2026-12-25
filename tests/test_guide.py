"""The help beside a case's answer (guide.py)."""

from legal_agentic_rag.case import ISSUES, ISSUES_BY_ID, _fits, detect_issue
from legal_agentic_rag.guide import FOLLOW_UPS, guide


def test_every_case_has_follow_ups():
    assert set(FOLLOW_UPS) == {issue.id for issue in ISSUES}
    assert guide("dismissal")["follow_ups"] == list(FOLLOW_UPS["dismissal"])
    assert guide(None) is None and guide("unknown") is None


def test_a_follow_up_stays_in_its_case():
    """Sent after an answer, a follow-up opens no case of its own (which would ask the
    facts again) and fits the open one, so it is answered with the facts given."""
    for issue_id, questions in FOLLOW_UPS.items():
        for question in questions:
            assert detect_issue(question) is None, question
            assert _fits(ISSUES_BY_ID[issue_id], question), question
