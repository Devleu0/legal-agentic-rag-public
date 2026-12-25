"""Write an answer and hold it to its sources (D-18).

The answer is checked by code, not by another model reading it sentence by sentence:
the articles it names (answer_check.check_articles), the dates and amounts it writes
(numbers.check_numbers) and, in a case, the rule findings it must not contradict
(plan.contradicted_rules). Anything off gets one rewrite told what to leave out. What is
still unbacked after that is taken out sentence by sentence; when that would take out
most of the answer, the whole answer is kept and flagged low confidence instead
(answer_unsupported, D-26). Whatever remains stays flagged on screen.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from legal_agentic_rag.answer_check import ArticleCheck, check_articles, drop_sentences
from legal_agentic_rag.graph import KnowledgeGraph
from legal_agentic_rag.numbers import NumberCheck, check_numbers
from legal_agentic_rag.plan import RULE_PREFIX

# Writes the answer: with nothing, the first time; for the rewrite, the articles no
# source backs, the rule findings it went against and the dates and amounts nothing
# backs (prompts.answer_prompt's avoid, contradicted, unverified).
Writer = Callable[[list[str] | None, list[str] | None, list[str] | None], str]


@dataclass
class CheckedAnswer:
    answer: str
    article_check: ArticleCheck
    # Rule findings the answer still goes against after its one rewrite.
    contradicted: list[str]
    number_check: NumberCheck
    # The trajectory steps taken, in order.
    steps: list[dict[str, Any]]
    # {"code": "answer_unsupported", "dropped": n, "sentences": m} when most of the
    # answer is unbacked and kept whole; None otherwise.
    unsupported: dict[str, Any] | None = None


def write_checked(
    write: Writer,
    question: str,
    facts: list[str],
    sources: list[dict[str, Any]],
    knowledge_graph: KnowledgeGraph,
    rule_check: Callable[[str], list[str]],
    model: str,
    document: str | None = None,
) -> CheckedAnswer:
    """The answer write gives, checked against sources (the ones it was written from),
    question and facts. rule_check reads the answer against the facts' rule findings
    (plan.contradicted_rules); model names the answer model in the trajectory. The
    uploaded document's dates and amounts stand as the person's facts (D-68), not as
    sources: it is never shown or cited."""
    steps: list[dict[str, Any]] = []
    stated = [question, *facts, *([document] if document else [])]
    started = time.perf_counter()
    answer = write(None, None, None)
    written = time.perf_counter()
    check = check_articles(answer, sources, knowledge_graph)
    against = rule_check(answer)
    numbers = check_numbers(answer, stated, sources)
    steps.append(
        {
            "step": "answer_generation",
            "model": model,
            "source_count": len(sources),
            "seconds": round(written - started, 2),
            "check_seconds": round(time.perf_counter() - written, 2),
        }
    )
    steps.append(
        {
            "step": "article_check",
            "checked_count": len(check.mentions),
            "unsupported_count": len(check.unsupported),
        }
    )
    if any(line.startswith(RULE_PREFIX) for line in facts):
        steps.append({"step": "rule_check", "contradicted_count": len(against)})
    steps.append({"step": "number_check", "unverified": numbers.unverified})
    if check.unsupported or against or numbers.unverified:
        # One rewrite without the articles no source backs, in line with the
        # rules' findings and without unbacked dates or amounts. Whatever is
        # still off stays flagged on screen.
        avoid = list(dict.fromkeys(f"{m.law} {m.article}" for m in check.unsupported))
        started = time.perf_counter()
        answer = write(avoid, against, numbers.unverified)
        check = check_articles(answer, sources, knowledge_graph)
        if against:
            against = rule_check(answer)
        numbers = check_numbers(answer, stated, sources)
        steps.append(
            {
                "step": "answer_rewrite",
                "avoided": avoid,
                "unsupported_count": len(check.unsupported),
                "contradicted_count": len(against),
                "unverified": numbers.unverified,
                "seconds": round(time.perf_counter() - started, 2),
            }
        )
    unsupported = None
    if check.unsupported or numbers.unverified:
        # Still unbacked after the rewrite: the sentences that carry an article no
        # source backs or a date or amount nothing backs are taken out, checked one
        # by one the same way. Mostly unbacked, the whole answer is kept instead and
        # shown with a low-confidence warning (the unbacked items stay flagged).
        written_answer = answer
        answer, dropped, total = drop_sentences(
            answer,
            lambda sentence: bool(
                check_articles(sentence, sources, knowledge_graph).unsupported
                or check_numbers(sentence, stated, sources).unverified
            ),
        )
        steps.append({"step": "sentence_check", "dropped": dropped, "sentences": total})
        if dropped and (dropped * 2 > total or not answer):
            unsupported = {"code": "answer_unsupported", "dropped": dropped, "sentences": total}
            steps.append({"step": "answer_low_confidence", "reason": "answer_unsupported"})
            answer = written_answer
            check = check_articles(answer, sources, knowledge_graph)
            numbers = check_numbers(answer, stated, sources)
        elif dropped:
            answer += f"\n\n(근거 자료로 확인되지 않는 날짜·금액·조문이 들어 있던 문장 {dropped}개를 뺐습니다.)"
            check = check_articles(answer, sources, knowledge_graph)
            numbers = check_numbers(answer, stated, sources)
    return CheckedAnswer(answer, check, against, numbers, steps, unsupported)
