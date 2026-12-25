from pathlib import Path

from legal_agentic_rag.chunk_store import ChunkStore, build_chunk_store
from legal_agentic_rag.eval.compare import abstained, parse_judgment, score_answer, summarize
from legal_agentic_rag.graph import KnowledgeGraph, build_graph_store
from claude_fake import FakeClaude, user_text


def _chunk(chunk_id, title, article, authority_type="statute", source_path=None):
    return {
        "id": chunk_id,
        "text": f"##### {article}\n본문",
        "metadata": {
            "document_id": title,
            "document_title": title,
            "authority_type": authority_type,
            "source_path": source_path or f"{title}.md",
            "article_number": article,
        },
    }


def _stores(tmp_path: Path):
    build_chunk_store([_chunk("aa" * 32, "근로기준법", "제26조"), _chunk("bb" * 32, "근로기준법", "제28조")], tmp_path / "c.sqlite3")
    build_graph_store(tmp_path / "c.sqlite3", tmp_path / "g.sqlite3", log_every=0)
    return KnowledgeGraph.load(tmp_path / "g.sqlite3"), ChunkStore(tmp_path / "c.sqlite3")


CASE = {"expected": [{"source_path": "근로기준법.md", "article_number": "제26조", "document_title": "근로기준법"}]}


def test_withholding_is_read_from_the_first_line():
    assert abstained("**답할 수 없음**\n한국 법으로 답할 수 없는 질문입니다.")
    assert abstained(None)
    assert not abstained("30일 전에 예고해야 합니다. 답할 수 없음은 아닙니다.")


def test_articles_are_scored_as_existing_missing_or_of_an_unknown_law(tmp_path: Path):
    graph, store = _stores(tmp_path)
    answer = "근로기준법 제26조에 따라 30일 전에 알려야 하고, 같은 법 제260조와 근로자보호특별법 제3조도 있습니다."

    scored = score_answer(CASE, answer, graph, store)

    assert scored["cites_expected"]
    assert [(m["law"], m["article"], m["status"]) for m in scored["mentions"]] == [
        ("근로기준법", "제26조", "exists"),
        ("근로기준법", "제260조", "no_article"),
        ("근로자보호특별법", "제3조", "unknown_law"),
    ]


def test_an_expected_precedent_counts_when_its_case_number_is_named(tmp_path: Path):
    graph, store = _stores(tmp_path)
    case = {"expected": [{"source_path": "precedent-kr-main/민사/대법원_2010-01-14_2009다12345.md", "article_number": ""}]}
    assert score_answer(case, "대법원 2009다 12345 판결에 따르면 …", graph, store)["cites_expected"]


def test_summary_counts_hallucinated_articles_among_answered_questions(tmp_path: Path):
    graph, store = _stores(tmp_path)
    row = lambda answer, answerable=True: {
        "category": "statute" if answerable else "unanswerable",
        "answerable": answerable,
        **score_answer(CASE if answerable else {}, answer, graph, store),
    }
    summary = summarize(
        [
            row("근로기준법 제26조"),
            row("근로기준법 제999조"),
            row("답할 수 없음\n모릅니다."),
            row("답할 수 없음", answerable=False),
            row("내일 서울은 맑아요.", answerable=False),
        ]
    )
    assert summary["answered"] == "2/3"
    assert summary["cites_expected"] == "1/3"
    assert summary["answers_with_missing_article"] == "1/2"
    assert summary["unanswerable_withheld"] == "1/2"


def test_a_judgment_needs_a_known_verdict():
    assert parse_judgment('{"verdict": "wrong", "false_claim": true, "reason": "3일이 아니다"}') == {
        "verdict": "wrong",
        "false_claim": True,
        "reason": "3일이 아니다",
    }
    assert parse_judgment('{"verdict": "maybe"}') is None
    assert parse_judgment("not json") is None


def test_summary_reports_judged_answers_against_all_questions():
    rows = [
        {"category": "statute", "answerable": True, "abstained": False, "cites_expected": True, "mentions": [],
         "judgment": {"verdict": "correct", "false_claim": False}},
        {"category": "statute", "answerable": True, "abstained": False, "cites_expected": False, "mentions": [],
         "judgment": {"verdict": "wrong", "false_claim": True}},
        {"category": "statute", "answerable": True, "abstained": True, "cites_expected": False, "mentions": []},
    ]
    summary = summarize(rows)
    assert summary["correct"] == "1/2" and summary["false_claim"] == "1/2"
    assert summary["correct_of_all"] == "1/3" and summary["false_claim_of_all"] == "1/3"


def test_a_longer_case_number_is_not_the_expected_one(tmp_path: Path):
    graph, store = _stores(tmp_path)
    case = {"expected": [{"source_path": "precedent-kr-main/민사/대법원_2010-01-14_2009다1234.md", "article_number": ""}]}
    assert not score_answer(case, "대법원 2009다12345 판결에 따르면 …", graph, store)["cites_expected"]
    assert score_answer(case, "대법원 2009다1234 판결에 따르면 …", graph, store)["cites_expected"]


def test_graders_see_answers_without_source_markers():
    from legal_agentic_rag.eval.compare import blind

    assert blind("30일 전에 예고해야 합니다 [1]. 예외가 있습니다【2】 [1, 3].") == "30일 전에 예고해야 합니다. 예외가 있습니다."
    assert blind("근로기준법 제26조 제1항") == "근로기준법 제26조 제1항"


SOURCES = "[근거 1] 형법 제307조\n##### 제307조 (명예훼손)\n공연히 사실을 적시하여 사람의 명예를 훼손한 자는 2년 이하의 징역이나 금고 또는 500만원 이하의 벌금에 처한다."


def test_a_grounded_false_claim_counts_only_with_evidence_from_the_sources():
    from legal_agentic_rag.eval.compare import parse_grounded_judgment

    quoted = parse_grounded_judgment(
        '{"verdict": "partial", "false_claim": true, "claim": "3년 이하의 징역", '
        '"evidence": "2년 이하의 징역이나 금고 또는 500만원 이하의 벌금에 처한다", "unchecked": ["정보통신망법 형량"], "reason": "형량"}',
        SOURCES,
    )
    assert quoted["false_claim"] and quoted["unchecked"] == ["정보통신망법 형량"]
    assert "evidence_missing" not in quoted

    # What the judge remembers is not evidence: 2년 is what the article says.
    remembered = parse_grounded_judgment(
        '{"verdict": "partial", "false_claim": true, "claim": "2년 이하의 징역", '
        '"evidence": "3년 이하의 징역 또는 1천만원 이하의 벌금", "reason": "형량이 틀렸다"}',
        SOURCES,
    )
    assert not remembered["false_claim"] and remembered["evidence_missing"]
    assert parse_grounded_judgment('{"verdict": "maybe"}', SOURCES) is None

    # A source's label line is not evidence (seen on 2026-11-04: S-ST-024).
    label = parse_grounded_judgment(
        '{"verdict": "partial", "false_claim": true, "evidence": "[근거 1] 형법 제307조", "reason": "형량"}', SOURCES
    )
    assert not label["false_claim"] and label["evidence_missing"]


def test_the_grounded_judge_reads_the_expected_and_named_articles(tmp_path: Path):
    from legal_agentic_rag.eval.compare import judge_sources

    graph, store = _stores(tmp_path)
    mentions = [
        {"law": "근로기준법", "article": "제28조", "status": "exists"},
        {"law": "근로기준법", "article": "제260조", "status": "no_article"},
    ]
    text = judge_sources(CASE, mentions, graph, store)
    assert text.startswith("[근거 1] 근로기준법 제26조")
    assert "[근거 2] 근로기준법 제28조" in text and "제260조" not in text
    # The expected article named again in the answer is shown once.
    again = judge_sources(CASE, [{"law": "근로기준법", "article": "제26조", "status": "exists"}], graph, store)
    assert again.count("[근거") == 1


def test_the_judge_with_sources_uses_the_grounded_prompt_and_the_date():
    from legal_agentic_rag.eval.compare import GROUNDED_JUDGE_PROMPT, JUDGE_PROMPT, judge

    client = FakeClaude(other='{"verdict": "correct", "false_claim": false, "reason": "맞다"}')
    assert judge(client, "claude-sonnet-5-5", "질문", "모범", "답", SOURCES, "2026-11-04")["verdict"] == "correct"
    grounded = client.calls[-1]
    assert grounded["model"] == "claude-sonnet-5-5" and grounded["system"] == GROUNDED_JUDGE_PROMPT
    assert "기준일: 2026-11-04" in user_text(grounded) and SOURCES in user_text(grounded)
    # The judge thinks at the model's default effort; no sampling settings are sent.
    assert "output_config" not in grounded and "temperature" not in grounded

    judge(client, "claude-sonnet-5-5", "질문", "모범", "답")
    assert client.calls[-1]["system"] == JUDGE_PROMPT


def test_the_held_out_set_is_locked_and_new():
    import json

    from legal_agentic_rag.eval.retrieval_eval import load_eval_set

    held = load_eval_set(Path("data/eval/heldout_v1.jsonl"))
    old = {json.loads(line)["question"] for line in Path("data/eval/legal_eval_v1.jsonl").read_text(encoding="utf-8").splitlines()}
    assert len({case["id"] for case in held}) == len(held)
    assert all(case["locked"] for case in held)
    assert not {case["question"] for case in held} & old
    assert all(case["ground_truth"] for case in held if case["answerable"])


def test_the_grounded_judge_also_reads_the_sources_our_answer_cites(tmp_path: Path):
    from legal_agentic_rag.eval.compare import judge_sources

    graph, store = _stores(tmp_path)
    case = {"expected": []}
    # [2] is 제28조 in the answer prompt's numbering; [9] is out of range and ignored.
    text = judge_sources(case, [], graph, store, "구제신청을 할 수 있습니다[2][9].", ["aa" * 32, "bb" * 32])
    assert text.startswith("[근거 1] 근로기준법 제28조") and "제26조" not in text
    # A baseline answer has no numbered sources.
    assert judge_sources(case, [], graph, store, "구제신청[2]", None) == ""
