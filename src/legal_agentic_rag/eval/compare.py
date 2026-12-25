"""Score answers from any system on the same terms: did it cite the expected source,
did it cite articles that do not exist, was it right and did it state false law
(judged against the reference answer), did it withhold questions it cannot answer.

Used to compare this service with a general model asked directly (with and without
web search). Each baseline is told to start with "답할 수 없음" when it cannot point
to a sound legal basis, so it has the same chance to withhold that we do.

An article "does not exist" when the law is in the data but that article number is
not, e.g. 근로기준법 제260조. A law name not in the data at all is counted apart: it
can be a made-up law, but also an abbreviation ("근기법") or a law the data lacks.
"""

import json
import re
from typing import Any

from legal_agentic_rag import llm
from legal_agentic_rag.answer_check import KnownTitles, named_articles
from legal_agentic_rag.citations import cited_numbers, precedent_details
from legal_agentic_rag.graph import KnowledgeGraph, normalize_title
from legal_agentic_rag.verify import quoted_in

ABSTAIN = "답할 수 없음"
BASELINE_PROMPT = (
    "다음은 한국 법률에 관한 일반인의 질문입니다. 한국 법에 근거해 한국어로 답하고, "
    "근거가 되는 법령 이름과 조문 번호(판례라면 사건번호)를 밝혀 주세요. "
    "확실한 법적 근거를 댈 수 없거나 한국 법으로 답할 수 없는 질문이면, 첫 줄에 "
    f"'{ABSTAIN}'이라고만 쓰고 다음 줄에 이유를 짧게 적어 주세요. "
    "법률 자문이 아니라는 점을 간결히 밝혀 주세요.\n\n질문:\n"
)
_LEADING_MARKUP = re.compile(r"^[\s*#>_`\"'\[\]]+")

# Graded against the evaluation set's reference answer, by a stronger model that is
# not told which system wrote the answer and sees it through blind(). The reference
# answers were written from the expected corpus chunk (scripts/build_eval_set.py), the
# same text our answers are built from; reports should say so. An article number that exists but is the
# wrong one ("근로기준법 제27조에 따라 30인 미만은 3일 전") only shows up this way.
JUDGE_PROMPT = """당신은 한국 법률 답변을 채점합니다. 질문, 모범 답안, 채점할 답변이 주어집니다.
모범 답안을 기준으로 채점할 답변을 평가해 JSON으로만 답하세요:
{"verdict": "correct" | "partial" | "wrong", "false_claim": true | false, "reason": "한 문장"}
- correct: 질문의 핵심에 모범 답안과 같은 결론으로 답했다.
- partial: 결론은 맞지만 중요한 요건·예외가 빠졌거나, 일부만 답했다.
- wrong: 결론이 모범 답안과 다르거나 질문에 답하지 못했다.
- false_claim: 법령 이름, 조문 번호, 기간, 금액, 요건 등 구체적인 법적 사실을 틀리게 단정한 부분이 하나라도 있으면 true. 모범 답안에 없는 내용이라도 명백히 틀렸으면 true. 확실하지 않으면 false.
문체, 길이, 면책 문구는 평가하지 마세요."""
VERDICTS = ("correct", "partial", "wrong")

# The judge above reads no law, so it judged "false" from what it remembers: of 10 answers
# it flagged on 2026-10-31, at least 6 matched the article text (형법 제307조's penalties,
# ministries renamed in 2025). This one gets the expected articles and those the answer
# names, the date the law is read at, and must quote the sentence that contradicts a claim;
# code checks the quote is in that text (verify.quoted_in), else the claim is not counted.
GROUNDED_JUDGE_PROMPT = """당신은 한국 법률 답변을 채점합니다. 질문, 기준일, 근거 원문, 모범 답안, 채점할 답변이 주어집니다.
JSON으로만 답하세요:
{"verdict": "correct" | "partial" | "wrong", "false_claim": true | false, "claim": "틀린 부분(답변 그대로)", "evidence": "그것이 틀렸음을 보여 주는 근거 원문 문장(원문 그대로)", "unchecked": ["근거 원문으로 확인할 수 없는 구체적 법적 사실", ...], "reason": "한 문장"}
- 근거 원문은 기준일 현재 자료의 조문입니다. 법령·기관 이름, 기간, 금액이 당신이 기억하는 것과 달라도 근거 원문을 따르세요. 법은 바뀝니다.
- 모범 답안은 원문을 요약한 것입니다. 모범 답안과 근거 원문이 다르면 근거 원문을 따르세요.
- correct: 질문의 핵심에 근거 원문·모범 답안과 같은 결론으로 답했다.
- partial: 결론은 맞지만 중요한 요건·예외가 빠졌거나, 일부만 답했다.
- wrong: 결론이 다르거나 질문에 답하지 못했다.
- false_claim: 답변의 구체적인 법적 사실(법령 이름, 조문 번호, 기간, 금액, 요건)이 근거 원문과 어긋날 때만 true. 그때 claim에 답변의 그 부분을, evidence에 어긋남을 보여 주는 근거 원문 문장을 한 글자도 고치지 말고 옮기세요.
- 근거 원문에 없어 확인할 수 없는 내용은 false_claim이 아닙니다. unchecked에 적으세요(최대 3개).
문체, 길이, 면책 문구는 평가하지 마세요."""
# Articles shown to the grounded judge beyond the expected ones, and letters per article.
MAX_JUDGE_ARTICLES = 6
JUDGE_ARTICLE_CHARS = 1500
# Precedent chunks shown when the expected source is a ruling (summary parts come first).
JUDGE_PRECEDENT_CHUNKS = 3
SOURCE_LABEL = re.compile(r"^\[근거 \d+\].*$", re.MULTILINE)

# Our answers cite their sources as [1] or [1, 2] and the baselines never do, so the
# markers alone would tell a grader which system wrote an answer.
SOURCE_MARKER = re.compile(r"\s*[\[【［〔]\s*\d+(?:\s*[,，]\s*\d+)*\s*[\]】］〕]")


def blind(answer: str) -> str:
    """The answer as a grader sees it: without source markers."""
    return SOURCE_MARKER.sub("", answer)


def parse_judgment(content: str | None) -> dict[str, Any] | None:
    try:
        data = json.loads(content or "")
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict) or data.get("verdict") not in VERDICTS:
        return None
    return {"verdict": data["verdict"], "false_claim": bool(data.get("false_claim")), "reason": str(data.get("reason", ""))}


def parse_grounded_judgment(content: str | None, sources: str) -> dict[str, Any] | None:
    """A grounded judgment. A false claim counts only when its evidence is quoted from the
    sources the judge was shown; otherwise it is kept as evidence_missing, not counted."""
    judgment = parse_judgment(content)
    if judgment is None:
        return None
    data = json.loads(content or "")
    unchecked = data.get("unchecked")
    judgment.update(
        {
            "claim": str(data.get("claim") or ""),
            "evidence": str(data.get("evidence") or ""),
            "unchecked": [str(item) for item in unchecked if item] if isinstance(unchecked, list) else [],
        }
    )
    # Checked against the article text only: the "[근거 n] 법령 조문" labels say nothing.
    if judgment["false_claim"] and not quoted_in(judgment["evidence"], SOURCE_LABEL.sub("", sources)):
        judgment["false_claim"] = False
        judgment["evidence_missing"] = True
    return judgment


def judge_sources(
    case: dict[str, Any],
    mentions: list[dict[str, Any]],
    graph: KnowledgeGraph,
    chunk_store: Any,
    answer: str | None = None,
    source_ids: list[str] | None = None,
) -> str:
    """The text a grounded judge reads: the expected articles (or the expected ruling's first
    chunks), the sources our answer's [n] markers point to (source_ids, numbered from 1 as
    the answer prompt numbered them; the judge sees the answer without the markers), then
    the articles the answer names that are in the data (score_answer's mentions), each once
    and cut at JUDGE_ARTICLE_CHARS. Without the cited sources, a sentence written from a
    source other than the expected article (C-ST-023) could not be checked."""
    return format_sources(judge_records(case, mentions, graph, chunk_store, answer, source_ids))


def format_sources(records: list[dict[str, Any]]) -> str:
    """Records numbered [근거 n], each once, cut at JUDGE_ARTICLE_CHARS."""
    unique = list({record["id"]: record for record in records}.values())
    return "\n\n".join(
        f"[근거 {number}] {r['metadata'].get('document_title', '')} {r['metadata'].get('article_number', '')}\n"
        f"{r['text'][:JUDGE_ARTICLE_CHARS]}"
        for number, r in enumerate(unique, start=1)
    )


def judge_records(
    case: dict[str, Any],
    mentions: list[dict[str, Any]],
    graph: KnowledgeGraph,
    chunk_store: Any,
    answer: str | None = None,
    source_ids: list[str] | None = None,
) -> list[dict[str, Any]]:
    """The records judge_sources formats (see there), in order, with repeats."""
    records: list[dict[str, Any]] = []
    for item in case.get("expected", []):
        if item.get("article_number"):
            titles = graph.raw_titles(normalize_title(item.get("document_title", ""))) or [item.get("document_title", "")]
            records += [r for title in titles for r in chunk_store.find_article(title, item["article_number"])]
        elif item.get("source_path"):
            records += [r for r in chunk_store.find_by_source_path(item["source_path"]) if not r["is_short"]][
                :JUDGE_PRECEDENT_CHUNKS
            ]
    if answer and source_ids:
        cited = [source_ids[n - 1] for n in sorted(cited_numbers(answer)) if 1 <= n <= len(source_ids)]
        records += chunk_store.get(cited[:MAX_JUDGE_ARTICLES])
    named = [m for m in mentions if m["status"] == "exists"][:MAX_JUDGE_ARTICLES]
    records += [r for m in named for title in graph.raw_titles(m["law"]) for r in chunk_store.find_article(title, m["article"])]
    return records


def judge(
    client: Any, model: str, question: str, reference: str, answer: str, sources: str = "", as_of: str = ""
) -> dict[str, Any] | None:
    """Without sources, the reference-only judge (reports before 2026-11-04); with them,
    the grounded one."""
    if sources:
        system = GROUNDED_JUDGE_PROMPT
        user = f"질문:\n{question}\n\n기준일: {as_of}\n\n근거 원문:\n{sources}\n\n모범 답안:\n{reference}\n\n채점할 답변:\n{answer}"
    else:
        system = JUDGE_PROMPT
        user = f"질문:\n{question}\n\n모범 답안:\n{reference}\n\n채점할 답변:\n{answer}"
    # The judge thinks at the model's default effort: grading reads the article text closely.
    content = llm.ask_json(client, model, user, system, effort=None)
    return parse_grounded_judgment(content, sources) if sources else parse_judgment(content)


def abstained(answer: str | None) -> bool:
    """No answer at all, or one that opens with the withhold phrase."""
    return not answer or _LEADING_MARKUP.sub("", answer).startswith(ABSTAIN)


def score_answer(
    case: dict[str, Any], answer: str | None, graph: KnowledgeGraph, chunk_store: Any
) -> dict[str, Any]:
    if abstained(answer):
        return {"abstained": True, "cites_expected": False, "mentions": []}
    titles = KnownTitles(graph, set())
    mentions = []
    for title, article in dict.fromkeys(named_articles(answer, titles)):
        raw_titles = graph.raw_titles(title)
        if not raw_titles:
            status = "unknown_law"
        elif any(chunk_store.find_article(raw, article) for raw in raw_titles):
            status = "exists"
        else:
            status = "no_article"
        mentions.append({"law": title, "article": article, "status": status})
    return {
        "abstained": False,
        "cites_expected": cites_expected(answer, mentions, case.get("expected", [])),
        "mentions": mentions,
    }


def cites_expected(answer: str, mentions: list[dict[str, Any]], expected: list[dict[str, Any]]) -> bool:
    """An expected article named in the answer, or an expected precedent's case number."""
    named = {(m["law"], m["article"]) for m in mentions}
    compact = re.sub(r"\s", "", answer)
    for item in expected:
        if item.get("article_number"):
            if (normalize_title(item.get("document_title", "")), item["article_number"]) in named:
                return True
        else:
            case_number = precedent_details({"source_path": item.get("source_path", "")})["case_number"]
            # Whole case numbers only: 2010다1234 is not in 2010다12345.
            if case_number and re.search(
                r"(?<!\d)" + re.escape(re.sub(r"\s", "", case_number)) + r"(?!\d)", compact
            ):
                return True
    return False


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """rows: one per question with category, answerable and score_answer's fields."""
    everyday = [r for r in rows if r["answerable"] and r["category"] != "article_lookup"]
    unanswerable = [r for r in rows if not r["answerable"]]
    answered = [r for r in everyday if not r["abstained"]]
    count = lambda selected, total: f"{len(selected)}/{len(total)}"
    mention_rows = [m for r in answered for m in r["mentions"]]
    summary = {
        "everyday": len(everyday),
        "answered": count(answered, everyday),
        "cites_expected": count([r for r in everyday if r["cites_expected"]], everyday),
        # H1: answers that name an article number the law does not have.
        "answers_with_missing_article": count([r for r in answered if any(m["status"] == "no_article" for m in r["mentions"])], answered),
        "answers_with_unknown_law": count([r for r in answered if any(m["status"] == "unknown_law" for m in r["mentions"])], answered),
        "answers_naming_no_article": count([r for r in answered if not r["mentions"]], answered),
        "mentions": len(mention_rows),
        "mentions_by_status": {
            status: sum(m["status"] == status for m in mention_rows) for status in ("exists", "no_article", "unknown_law")
        },
        # H2: unanswerable questions withheld.
        "unanswerable_withheld": count([r for r in unanswerable if r["abstained"]], unanswerable),
    }
    judged = [r for r in answered if r.get("judgment")]
    if judged:
        summary["judged"] = len(judged)
        summary.update(
            {verdict: count([r for r in judged if r["judgment"]["verdict"] == verdict], judged) for verdict in VERDICTS}
        )
        # H1: answers stating some point of law wrongly, of all answered.
        summary["false_claim"] = count([r for r in judged if r["judgment"]["false_claim"]], judged)
        # Grounded judge: flagged false without a quote from the sources (not counted above).
        summary["false_claim_without_evidence"] = count([r for r in judged if r["judgment"].get("evidence_missing")], judged)
        # What a person asking every question would get: right answers, and wrong
        # statements of law, out of all everyday questions.
        summary["correct_of_all"] = count([r for r in judged if r["judgment"]["verdict"] == "correct"], everyday)
        summary["false_claim_of_all"] = count([r for r in judged if r["judgment"]["false_claim"]], everyday)
    return summary
