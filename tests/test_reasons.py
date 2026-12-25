"""Every trust reason code has its wording in one table (reasons.REASONS)."""

import re
from pathlib import Path

from legal_agentic_rag.citations import user_reasons
from legal_agentic_rag.reasons import REASONS, UNSURE, developer_reason, user_reason
from legal_agentic_rag.trust import TrustAssessment

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "legal_agentic_rag"
# A reason code written or compared in the code: {"code": "no_results"}, code["code"] == "verify_failed".
CODE_LITERAL = re.compile(r"""\{"code": "(\w+)"|\["code"\] == "(\w+)\"""")
# One code of each kind with the fields its emitter gives it.
SAMPLES = {
    "no_results": {},
    "unknown_law": {"names": ["없는법"]},
    "low_relevance": {"similarity": 0.5123},
    "low_authority": {"authority_type": "administrative_rule"},
    "scattered": {"documents": 4},
    "no_article": {},
    "not_verified": {"checked": 10},
    "verify_failed": {},
    "named_source_missing": {"names": ["울산광역시 동구"]},
    "answer_unsupported": {"dropped": 3, "sentences": 4},
    "scheduled_only": {"dates": ["2027-01-01"]},
    "below_threshold": {"score": 0.31, "threshold": 0.45},
}
# Codes deliberately never shown to the person (the table entry says why).
NOT_SHOWN = {"scheduled_only", "below_threshold"}


def _assessment(*codes: dict) -> TrustAssessment:
    return TrustAssessment(0.3, 0.45, "insufficient", 0, 0, 0, 0, False, reason_codes=list(codes))


def test_every_code_the_modules_use_is_in_the_table():
    used = {
        name
        for path in PACKAGE.rglob("*.py")
        if path.name != "reasons.py"
        for match in CODE_LITERAL.finditer(path.read_text(encoding="utf-8"))
        for name in match.groups()
        if name
    }
    assert used, "the pattern found no reason codes at all"
    assert used <= set(REASONS), f"codes without wording in reasons.REASONS: {sorted(used - set(REASONS))}"


def test_every_code_has_both_wordings():
    assert set(SAMPLES) == set(REASONS), "add a sample for each new code"
    for name, fields in SAMPLES.items():
        code = {"code": name, **fields}
        developer = developer_reason(code)
        assert developer and developer != name, name
        user = user_reason(code)
        if name in NOT_SHOWN:
            assert user is None, name
        else:
            assert user and user != developer, name


def test_a_code_not_in_the_table_is_named_for_developers_and_hidden_from_users():
    assert developer_reason({"code": "something_new"}) == "something_new"
    assert user_reason({"code": "something_new"}) is None


def test_the_score_alone_is_said_only_when_nothing_else_explains_it():
    below = {"code": "below_threshold", "score": 0.31, "threshold": 0.45}
    assert user_reasons(_assessment(below)) == [UNSURE]
    assert user_reasons(_assessment({"code": "no_article"}, below)) == ["질문에 직접 답하는 조문을 짚어 내지 못했어요."]
    assert user_reasons(_assessment({"code": "scheduled_only", "dates": ["2027-01-01"]})) == []
