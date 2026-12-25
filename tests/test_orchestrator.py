from dataclasses import replace
from types import SimpleNamespace

from legal_agentic_rag.config import get_settings
from legal_agentic_rag.graph import KnowledgeGraph
from legal_agentic_rag.orchestrator import LegalOrchestrator
from legal_agentic_rag.prompts import answer_prompt
from claude_fake import FakeClaude, user_text


class FakeVectorStore:
    def embed(self, query):
        return [1.0]

    def search_by_vector(self, vector, top_k, authority_types=None):
        if authority_types != ("statute",):
            return []
        return [
            {
                "id": "article-1",
                "text": "제1조 목적 조문",
                "distance": 0.25,
                "metadata": {
                    "document_title": "예시 법률",
                    "article_number": "제1조",
                    "authority_type": "statute",
                    "source_path": "sample.md",
                },
            }
        ]

    def get(self, ids):
        return []


class EmptyVectorStore:
    def embed(self, query):
        return [1.0]

    def search_by_vector(self, vector, top_k, authority_types=None):
        return []

    def get(self, ids):
        return []


def FakeClient():
    return FakeClaude(answer="근거에 따른 답변입니다.")


def test_orchestrator_answers_only_when_trust_meets_threshold():
    orchestrator = LegalOrchestrator(
        # One close statute hit without a guessed article scores 0.4 (relevance + authority).
        replace(get_settings(), web_search_enabled=False, trust_threshold=0.4, verify_sources=False),
        FakeClient(),
        FakeVectorStore(),
        KnowledgeGraph.empty(),
    )

    response = orchestrator.query("예시 법률 제1조의 내용은?")

    assert response["status"] == "ANSWERED"
    assert response["answer"] == "근거에 따른 답변입니다."
    assert response["trust"]["trust_score"] >= response["trust"]["threshold"]
    assert response["trust_score"] == response["trust"]["trust_score"]
    assert response["citations"][0]["article_number"] == "제1조"
    # Follow-ups come only from laws the answer cited; this answer cited none.
    assert response["suggested_questions"] == []


def _orchestrator_answering(*answers):
    """An orchestrator whose answer model returns these answers in turn."""
    prompts = []

    def answer(kwargs):
        prompts.append(user_text(kwargs))
        return answers[min(len(prompts), len(answers)) - 1]

    orchestrator = LegalOrchestrator(
        replace(get_settings(), web_search_enabled=False, trust_threshold=0.4, verify_sources=False),
        FakeClaude(answer=answer),
        FakeVectorStore(),
        KnowledgeGraph.empty(),
    )
    return orchestrator, prompts


def test_an_answer_naming_an_unbacked_article_is_rewritten_once_without_it():
    orchestrator, prompts = _orchestrator_answering(
        "예시 법률 제1조[1]와 민법 제750조에 따라 배상해야 합니다.",
        "예시 법률 제1조[1]에 따라 배상해야 합니다.",
    )

    response = orchestrator.query("예시 법률 제1조의 내용은?")

    assert len(prompts) == 2
    assert "언급하지 말고" in prompts[1] and "민법 제750조" in prompts[1]
    assert response["answer"] == "예시 법률 제1조[1]에 따라 배상해야 합니다."
    assert response["article_check"]["unsupported"] == []
    assert [step["step"] for step in response["trajectory"]][-3:] == ["article_check", "number_check", "answer_rewrite"]


def test_a_sentence_still_unbacked_after_the_rewrite_is_taken_out():
    orchestrator, prompts = _orchestrator_answering("예시 법률 제1조[1]에 따라 배상해야 합니다. 민법 제750조도 적용됩니다.")

    response = orchestrator.query("예시 법률 제1조의 내용은?")

    assert len(prompts) == 2  # one rewrite, no more
    assert response["status"] == "ANSWERED"
    assert response["answer"].startswith("예시 법률 제1조[1]에 따라 배상해야 합니다.\n\n(근거 자료로 확인되지 않는")
    assert "제750조" not in response["answer"]
    assert response["article_check"]["unsupported"] == []
    assert {"step": "sentence_check", "dropped": 1, "sentences": 2} in response["trajectory"]


def test_an_answer_mostly_unbacked_after_the_rewrite_is_shown_with_a_warning():
    orchestrator, _ = _orchestrator_answering("예시 법률 제1조[1]와 민법 제750조에 따라 배상해야 합니다.")

    response = orchestrator.query("예시 법률 제1조의 내용은?")

    assert response["status"] == "ANSWERED"
    assert response["answer"] == "예시 법률 제1조[1]와 민법 제750조에 따라 배상해야 합니다."
    assert response["low_confidence"] is True and response["message"].startswith("신뢰도가 낮은 답변")
    # The unbacked article stays flagged on screen.
    assert response["article_check"]["unsupported"]
    assert response["trust"]["label"] == "insufficient"
    assert any(code["code"] == "answer_unsupported" for code in response["trust"]["reason_codes"])
    assert "근거 자료로 확인되지 않았어요" in response["warnings"][-1]


def test_an_article_the_case_lines_cite_is_a_source_and_not_flagged(tmp_path):
    from legal_agentic_rag.chunk_store import ChunkStore, build_chunk_store
    from legal_agentic_rag.graph import build_graph_store

    def chunk(chunk_id, title, article, text):
        metadata = {"document_id": title, "document_title": title, "authority_type": "statute", "source_path": f"{title}.md", "article_number": article}
        return {"id": chunk_id, "text": text, "metadata": metadata}

    deadline = chunk("aa" * 32, "민법", "제161조", "##### 제161조 (공휴일 등과 기간의 만료점)\n기간의 말일이 토요일 또는 공휴일에 해당한 때에는 기간은 그 익일로 만료한다.")
    build_chunk_store([deadline], tmp_path / "chunks.sqlite3")
    build_graph_store(tmp_path / "chunks.sqlite3", tmp_path / "graph.sqlite3", log_every=0)

    class MeasuringVectorStore(FakeVectorStore):
        def distances(self, vector, ids):
            return {i: 0.6 for i in ids}

    answers = ["예시 법률 제1조[1]에 따라 신청하되, 마지막 날이 토요일이라 2027-01-18까지입니다(민법 제161조)."]
    orchestrator, prompts = _orchestrator_answering(*answers)
    orchestrator = LegalOrchestrator(
        replace(get_settings(), web_search_enabled=False, trust_threshold=0.4, question_rewrite=False, verify_sources=False),
        orchestrator.client,
        MeasuringVectorStore(),
        KnowledgeGraph.load(tmp_path / "graph.sqlite3"),
        ChunkStore(tmp_path / "chunks.sqlite3"),
    )
    # Code wrote this line (case.derived_lines); no search would find 민법 제161조.
    fact = "부당해고 구제신청 기한(계산, 해고일부터 3개월): 2027-01-16까지 (주말이라 2027-01-18까지, 민법 제161조)"

    response = orchestrator.query("예시 법률 제1조의 내용은?", facts=[fact])

    assert len(prompts) == 1  # nothing to rewrite
    assert response["article_check"]["unsupported"] == []
    assert {"law": "민법", "article": "제161조", "status": "source"} in response["article_check"]["mentions"]
    assert any(c["article_number"] == "제161조" for c in response["citations"])
    # An article the model adds on its own is still caught, and its sentence taken out.
    orchestrator, prompts = _orchestrator_answering("예시 법률 제1조[1]에 따라 배상해야 합니다. 민법 제750조도 적용됩니다.")
    assert "제750조" not in orchestrator.query("예시 법률 제1조의 내용은?", facts=[fact])["answer"]


def test_sources_not_yet_in_force_are_marked_with_their_date():
    source = {"id": "a", "text": "본문", "metadata": {"document_title": "근로기준법", "article_number": "제26조", "effective_date": "2999-06-10"}}
    current = {"id": "b", "text": "본문", "metadata": {"document_title": "민법", "article_number": "제750조", "effective_date": "2020-01-01"}}

    prompt = answer_prompt("질문", [source, current])

    assert "[1] (시행 예정 2999-06-10) 근로기준법 제26조" in prompt
    assert "[2] 민법 제750조" in prompt


def test_sources_nobody_could_read_are_answered_from_with_a_warning():
    """The source check failing (other=None raises) still answers, flagged low confidence."""
    client = FakeClient()
    orchestrator = LegalOrchestrator(
        replace(get_settings(), web_search_enabled=False, trust_threshold=0.4, question_rewrite=False, verify_sources=True),
        client,
        FakeVectorStore(),
        KnowledgeGraph.empty(),
    )

    response = orchestrator.query("해고하려면 며칠 전에 알려야 하나요?")

    assert response["status"] == "ANSWERED" and response["answer"]
    assert response["low_confidence"] is True
    assert "verify_failed" in [code["code"] for code in response["trust"]["reason_codes"]]
    assert "다시 보내" in response["suggested_action"]
    assert any("확인하지 못했어요" in reason for reason in response["warnings"])
    assert len(client.calls) == 3  # two tries at the check, then the answer


def test_orchestrator_answers_with_a_low_confidence_warning_below_threshold():
    orchestrator = LegalOrchestrator(
        replace(get_settings(), web_search_enabled=False),
        FakeClient(),
        EmptyVectorStore(),
        KnowledgeGraph.empty(),
    )

    response = orchestrator.query("검색 결과가 없는 질문")

    assert response["status"] == "ANSWERED"
    assert response["low_confidence"] is True
    assert response["message"].startswith("신뢰도가 낮은 답변입니다.")
    assert response["trust_score"] < response["threshold"]
    assert response["answer"]
    assert response["warnings"] and response["reasons"]


def test_follow_ups_after_an_answer_stay_within_the_cited_laws():
    def source(chunk_id, title, article):
        return {"id": chunk_id, "text": "", "metadata": {"document_title": title, "article_number": article, "authority_type": "statute"}}

    from legal_agentic_rag.retrieval import Retrieval

    retrieval = Retrieval(vector_results=[source("a", "민법", "제1000조"), source("b", "민법", "제1003조"), source("c", "지방세기본법", "제21조")])
    citations = [
        {"document_title": "민법", "cited_in_answer": True},
        {"document_title": "민법", "cited_in_answer": False},
        {"document_title": "지방세기본법", "cited_in_answer": False},
    ]

    sources = LegalOrchestrator._follow_up_sources(retrieval, citations)

    assert [s["id"] for s in sources] == ["b"]


def test_an_answer_against_a_rule_finding_is_rewritten_in_line_with_it():
    orchestrator, prompts = _orchestrator_answering(
        "4명 이하 사업장이라 해고 예고 규정이 적용되지 않습니다[1].",
        "해고 예고 규정은 4명 이하 사업장에도 적용됩니다[1].",
    )
    checks = []

    def check(kwargs):
        if "[판단]" not in user_text(kwargs):
            raise RuntimeError("only the rule check is faked")  # e.g. source verification
        checks.append(user_text(kwargs))
        return '{"contradicted": [1]}' if len(checks) == 1 else '{"contradicted": []}'

    orchestrator.client.other = check
    rule = "판단(규칙): 해고 예고(제26조)는 4명 이하 사업장에도 적용됩니다."

    response = orchestrator.query("예시 법률 제1조의 내용은?", facts=["사업장 인원: 4명 이하", rule])

    assert len(prompts) == 2 and "이 판단에 맞게" in prompts[1]
    assert response["answer"].startswith("해고 예고 규정은 4명 이하")
    assert response["rule_check"] == {"contradicted": []}
    assert [step["step"] for step in response["trajectory"]][-3:] == ["rule_check", "number_check", "answer_rewrite"]


def test_a_date_nothing_backs_is_rewritten_out_and_what_remains_is_taken_out():
    orchestrator, prompts = _orchestrator_answering(
        "예시 법률 제1조[1]에 따라 2026년 1월 15일까지 신청하세요.",
        "예시 법률 제1조[1]에 따라 2027-01-16까지 신청하세요.",
    )
    response = orchestrator.query("예시 법률 제1조의 내용은?", facts=["기한(계산): 2027-01-16까지"])
    assert len(prompts) == 2 and "2026-01-15" in prompts[1]
    assert response["number_check"] == {"unverified": []}

    orchestrator, prompts = _orchestrator_answering("예시 법률 제1조[1]에 따라 받을 수 있습니다. 금액은 3,000,000원입니다.")
    response = orchestrator.query("예시 법률 제1조의 내용은?")
    assert len(prompts) == 2  # one rewrite, no more
    assert "3,000,000원" not in response["answer"]
    assert response["number_check"] == {"unverified": []}


def test_steps_are_reported_as_they_finish_then_the_result():
    orchestrator, _ = _orchestrator_answering("예시 법률 제1조[1]에 따라 배상해야 합니다.")
    events = list(orchestrator.query_events("예시 법률 제1조의 내용은?"))
    assert [data for event, data in events if event == "stage"] == ["retrieve", "assess", "answer"]
    assert events[-1][0] == "result" and events[-1][1]["status"] == "ANSWERED"


def test_the_answer_is_written_from_the_confirmed_sources_and_a_few_others_in_screen_order():
    from legal_agentic_rag.orchestrator import select_sources

    sources = [{"id": f"s{i}", "text": "", "metadata": {}} for i in range(1, 11)]

    chosen = select_sources(sources, ["s7", "s3"], extra=2)

    assert [s["id"] for s in chosen] == ["s1", "s2", "s3", "s7"]
    assert [s["id"] for s in select_sources(sources, None, extra=3)] == ["s1", "s2", "s3"]
    assert [s["id"] for s in select_sources(sources, ["s9"], extra=0)] == ["s9"]
    # The rewording's precedents are given besides, in screen order, never twice.
    assert [s["id"] for s in select_sources(sources, ["s3"], extra=1, also=["s8", "s1"])] == ["s1", "s3", "s8"]


def test_markers_written_over_the_shorter_list_are_mapped_to_the_screen_numbers():
    from types import SimpleNamespace

    from legal_agentic_rag.retrieval import Retrieval

    prompts = []

    def answer(kwargs):
        prompts.append(kwargs)
        return "첫 조문[1]과 확인된 조문[2]에 따릅니다[1, 2]."

    def source(i, confirmed_text=""):
        return {"id": f"s{i}", "text": f"제{i}조 본문 {confirmed_text}", "distance": 0.3,
                "metadata": {"document_title": "예시 법률", "article_number": f"제{i}조", "authority_type": "statute", "source_path": "x.md"}}

    class Store:
        def embed(self, query):
            return [1.0]

        def search_by_vector(self, vector, top_k, authority_types=None):
            return [source(i) for i in range(1, 7)] if authority_types == ("statute",) else []

        def get(self, ids):
            return []

    settings = replace(get_settings(), web_search_enabled=False, trust_threshold=0.4, verify_sources=False,
                       answer_extra_sources=1, answer_model="claude-sonnet-5-5")
    orchestrator = LegalOrchestrator(settings, FakeClaude(answer=answer), Store(), KnowledgeGraph.empty())
    # Pretend the reader confirmed source 5: the answer sees [1] = s1 and [2] = s5.
    orchestrator._assess = lambda state: {
        **LegalOrchestrator._assess(orchestrator, state),
    }
    from legal_agentic_rag.trust import assess_trust
    from legal_agentic_rag.verify import Verification

    original = orchestrator._assess

    def assess(state):
        retrieval = orchestrator._retrieval(state)
        assessment = assess_trust(retrieval, 0.4, Verification(supporting=["s5"], checked=[f"s{i}" for i in range(1, 7)], quotes={"s5": "제5조 본문"}))
        return {"assessment": assessment, "verification": None, "trajectory": state.get("trajectory", [])}

    orchestrator.workflow = None
    orchestrator._assess = assess
    orchestrator.workflow = orchestrator._build_workflow()

    response = orchestrator.query("예시 법률은?")

    assert prompts[0]["model"] == "claude-sonnet-5-5"
    assert prompts[0]["output_config"] == {"effort": settings.answer_effort}
    prompt = user_text(prompts[0])
    assert "[1] 예시 법률 제1조" in prompt and "[2] (검토 완료) 예시 법률 제5조" in prompt and "제3조" not in prompt
    assert response["answer"] == "첫 조문[1]과 확인된 조문[5]에 따릅니다[1, 5]."
    assert [c["number"] for c in response["citations"] if c["cited_in_answer"]] == [1, 5]
    assert {"step": "answer_generation", "model": "claude-sonnet-5-5", "source_count": 2} == {
        k: v for step in response["trajectory"] if step["step"] == "answer_generation" for k, v in step.items() if k in {"step", "model", "source_count"}
    }


def test_the_answer_is_told_which_annexes_the_sources_point_to_but_do_not_hold():
    source = {"id": "a", "text": "층간소음의 기준은 별표 2와 같다.", "metadata": {"document_title": "층간소음 규칙", "article_number": "제3조"}}

    prompt = answer_prompt("층간소음 기준이 몇 데시벨인가요?", [source])

    assert "별표 2의 내용(표·기준·금액)은 근거에 들어 있지 않습니다" in prompt
    assert "별표" not in answer_prompt("질문", [{"id": "b", "text": "본문", "metadata": {}}])


def test_a_precedent_is_named_by_court_date_and_case_number():
    """Its title is only the case name, shared by thousands; without the number no KLAC
    answer could name the precedent it used (2026-11-12)."""
    source = {
        "id": "p",
        "text": "임차인이 이의를 제기하면 ...",
        "metadata": {
            "authority_type": "precedent",
            "document_title": "임차보증금반환",
            "source_path": "precedent-kr-main/민사/대법원/대법원_2002-09-04_2001다64615.md",
        },
    }
    prompt = answer_prompt("질문", [source])
    assert "[1] 대법원 2002. 9. 4. 선고 2001다64615 판결 (임차보증금반환)" in prompt
