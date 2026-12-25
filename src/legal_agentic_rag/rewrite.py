"""Turn an everyday question into legal wording, the laws it falls under and candidate articles.

People ask "회사가 직원을 해고하려면 며칠 전에 미리 알려야 하나요?"; the law says
"해고의 예고" in 근로기준법 제26조. Searching the question as written misses the
statute, so a small model rewrites it once: one sentence in legal terms to search
with, the laws the question falls under, and the articles it thinks answer it.

The model gets the law right far more often than the article number: on 71 everyday
questions gpt-4o-mini named the right law 56 times and the right article 41 times
(2026-11-04 analysis, 2.2; docs/decisions.md D-05). So the model is asked for the laws
and a few candidate articles rather than "the one it is sure of": the articles are
looked up as they are, and the laws are searched article by article against the
rewording (retrieval.find_scoped_articles), which put the right article among the
candidates for 54 of the 71. The reader (verify.py) does the filtering; neither the
laws nor the articles count as the exact match a person typing "민법 제750조" gets.
"""

import json
import logging
from dataclasses import dataclass, field
from typing import Any

from legal_agentic_rag import llm

MAX_ARTICLES = 5
MAX_LAWS = 3

PROMPT = """당신은 한국 법률 검색 보조입니다. 일반인의 질문을 법령 검색에 쓰도록 바꿉니다.
JSON으로만 답하세요: {"query": "...", "laws": ["...", ...], "articles": ["...", ...]}
- query: 질문을 법률 용어로 다시 쓴 한 문장. 조문 제목에 쓰이는 핵심 법률 용어(예: 해고의 예고, 청약철회, 육아휴직, 수습 근로자, 상속의 포기)를 꼭 넣고, 질문에 없는 사실을 지어내지 마세요.
- laws: 이 질문이 속하는 법령의 공식 이름(법률·시행령·시행규칙 구분 포함, 예: "근로기준법", "근로기준법 시행령"). 가장 직접 관계된 것부터, 최대 3개.
- articles: 이 질문에 답할 가능성이 큰 조문을 "공식 법령명 제N조" 형식으로 3~5개. 가장 가능성이 큰 것부터 적습니다. 번호가 조금 틀려도 괜찮으니(이웃 조문도 적을 수 있음) 비워 두지 마세요. 나중에 원문을 읽고 걸러냅니다.
- 질문이 한국 법과 관계없거나, 없는 법·조문을 전제하면 laws와 articles를 빈 목록으로 두세요."""

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Interpretation:
    """How the question was understood: shown to the person and used for search."""

    query: str
    articles: list[str] = field(default_factory=list)
    # Laws the question falls under ("근로기준법"); their articles are searched by the rewording.
    laws: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"query": self.query, "articles": list(self.articles), "laws": list(self.laws)}


def _strings(value: Any, limit: int) -> list[str]:
    return list(
        dict.fromkeys(item.strip() for item in (value if isinstance(value, list) else []) if isinstance(item, str) and item.strip())
    )[:limit]


def parse_interpretation(question: str, content: str) -> Interpretation:
    """Read the model's JSON; anything unusable falls back to the question itself."""
    try:
        data = json.loads(content)
    except (TypeError, json.JSONDecodeError):
        return Interpretation(question)
    if not isinstance(data, dict):
        return Interpretation(question)
    query = data.get("query")
    return Interpretation(
        query=query.strip() if isinstance(query, str) and query.strip() else question,
        articles=_strings(data.get("articles"), MAX_ARTICLES),
        laws=_strings(data.get("laws"), MAX_LAWS),
    )


def interpret(question: str, client: Any, model: str) -> Interpretation:
    """One small-model call; on failure search goes on with the question as written."""
    try:
        reply = llm.ask_json(client, model, question, PROMPT)
    except Exception as error:  # the answer must not fail because the rewrite did
        logger.warning("Question rewrite failed: %s", type(error).__name__)
        return Interpretation(question)
    return parse_interpretation(question, reply)
