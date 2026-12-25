"""Trust reason codes and their wording, in one place.

The trust assessment (trust.assess_trust) and the answer check (answer_writer.write_checked)
say why a score is what it is with reason codes, e.g. {"code": "not_verified", "checked": 10}.
Each code has two wordings here:

- developer: kept in TrustAssessment.reasons and the audit log (developer_reason).
- user: the warning a low-confidence answer is shown with (citations.user_reasons, D-26),
  in words a resident can act on. None when the code is never shown to the person; the
  entry says why.

A code added in one module but not here would reach the audit log as its bare name and
never reach the screen; tests/test_reasons.py checks every code the modules emit is here.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

# A fixed sentence, or one built from the code's fields.
Wording = str | Callable[[dict[str, Any]], str]


@dataclass(frozen=True)
class Reason:
    developer: Wording
    user: Wording | None


def _names(code: dict[str, Any]) -> str:
    return ", ".join(code["names"])


REASONS: dict[str, Reason] = {
    "no_results": Reason(
        "질의와 관련된 문서를 검색하지 못했습니다.",
        "질문과 관련된 법령 문서를 찾지 못했어요.",
    ),
    "unknown_law": Reason(
        lambda code: f"질문에 나온 법령을 자료에서 찾지 못했습니다: {_names(code)}",
        "질문에 나온 법령을 자료에서 찾지 못했어요. 법령 이름을 확인해 주세요.",
    ),
    "low_relevance": Reason(
        lambda code: f"가장 가까운 문서의 유사도가 낮습니다 ({code['similarity']:.2f}).",
        "찾은 문서가 질문 내용과 충분히 가깝지 않아요.",
    ),
    "low_authority": Reason(
        "가장 가까운 문서가 법률·판례가 아닌 행정규칙 또는 웹 자료입니다.",
        "가장 가까운 자료가 법률·판례가 아닌 행정규칙이에요.",
    ),
    "scattered": Reason(
        lambda code: f"상위 문서 {code['documents']}건이 모두 다른 문서라 한 근거로 모이지 않습니다.",
        "찾은 문서들이 서로 다른 법령이라 하나의 근거로 모이지 않아요.",
    ),
    "no_article": Reason(
        "질문을 풀어 짚은 조문 중 질문과 가까운 것이 없습니다.",
        "질문에 직접 답하는 조문을 짚어 내지 못했어요.",
    ),
    "not_verified": Reason(
        lambda code: f"검토한 자료 {code['checked']}건 중 질문에 직접 답하는 것이 없습니다.",
        "찾은 자료를 하나씩 읽어 봤지만 질문에 직접 답하는 내용이 없었어요.",
    ),
    "verify_failed": Reason(
        "찾은 자료가 질문에 답하는지 확인하는 단계가 실패해, 확인되지 않은 자료로 답했습니다.",
        "찾은 자료가 질문에 답하는지 확인하지 못했어요. 확인되지 않은 자료로 쓴 답이에요.",
    ),
    "named_source_missing": Reason(
        lambda code: f"질문한 {_names(code)}이 아닌 다른 지역·기관의 자료만 질문에 답하는 것으로 확인됐습니다.",
        lambda code: (
            f"질문한 {_names(code)}의 자료가 아니라 다른 지역·기관의 비슷한 규정만 찾았어요. "
            "지역이나 기관 이름을 확인해 주세요."
        ),
    ),
    "answer_unsupported": Reason(
        "답변 속 날짜·금액·조문 대부분이 근거로 확인되지 않았습니다.",
        "답변 속 날짜·금액·조문 대부분이 근거 자료로 확인되지 않았어요. 표시된 항목은 꼭 따로 확인해 주세요.",
    ),
    # Never shown as a warning: its cap (trust.SCHEDULED_CAP) is above the threshold, the
    # answer is told to give the date (D-16), and the screen tags the source "시행 예정".
    "scheduled_only": Reason(
        lambda code: (
            f"답의 근거가 모두 아직 시행 전인 조문입니다({', '.join(code['dates'])} 시행). "
            "지금 적용되는 내용은 다를 수 있습니다."
        ),
        None,
    ),
    # The score itself is behind "판단 기준" on screen: said in words (UNSURE) only when
    # no other reason explains the low confidence (citations.user_reasons).
    "below_threshold": Reason(
        lambda code: f"통합 신뢰도 {code['score']:.2f}가 기준값 {code['threshold']:.2f}보다 낮습니다.",
        None,
    ),
}

# A low-confidence answer's warning when no reason above has user words.
UNSURE = "찾은 자료만으로는 확실하게 답하기 어려워요."


def _say(wording: Wording, code: dict[str, Any]) -> str:
    return wording if isinstance(wording, str) else wording(code)


def developer_reason(code: dict[str, Any]) -> str:
    """The code in a developer's words; a code not in REASONS, as its bare name."""
    reason = REASONS.get(code["code"])
    return _say(reason.developer, code) if reason else code["code"]


def user_reason(code: dict[str, Any]) -> str | None:
    """The code in a resident's words; None when it is not shown to the person."""
    reason = REASONS.get(code["code"])
    return _say(reason.user, code) if reason and reason.user is not None else None
