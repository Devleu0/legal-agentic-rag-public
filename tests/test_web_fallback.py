import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from legal_agentic_rag.chunk_store import ChunkStore, build_chunk_store
from legal_agentic_rag.config import get_settings
from legal_agentic_rag.graph import KnowledgeGraph, build_graph_store
from legal_agentic_rag.orchestrator import LegalOrchestrator
from claude_fake import FakeClaude, user_text

NOTICE_ID = "aa" * 32
RULE_ID = "cc" * 32
QUESTION = "직원을 내보내려면 언제까지 말해야 하나요?"


def _chunk(chunk_id, title, article, text, authority_type):
    return {
        "id": chunk_id,
        "text": text,
        "metadata": {
            "document_id": title,
            "document_title": title,
            "authority_type": authority_type,
            "source_path": f"{title}.md",
            "article_number": article,
        },
    }


# Other articles of the same law, as POST /case passes the issue's articles to search.
OTHER_ARTICLES = [f"제{number}조" for number in range(30, 40)]


def _stores(tmp_path: Path) -> tuple[ChunkStore, KnowledgeGraph]:
    build_chunk_store(
        [
            *(
                _chunk(f"{index:02x}" * 32, "근로기준법", article,
                       f"##### {article} (다른 조문)\n사용자는 이 조문에서 정한 사항을 지켜야 하며 근로자에게 알려야 한다.", "statute")
                for index, article in enumerate(OTHER_ARTICLES, start=1)
            ),
            _chunk(NOTICE_ID, "근로기준법", "제26조",
                   "##### 제26조 (해고의 예고)\n사용자는 근로자를 해고하려면 적어도 30일 전에 예고를 하여야 한다.", "statute"),
            _chunk(RULE_ID, "어느 기관 당직 규정", "제15조",
                   "##### 제15조 (당직)\n당직 근무자는 미리 알려야 한다. 당직 근무 순서는 따로 정한다.", "administrative_rule"),
        ],
        tmp_path / "chunks.sqlite3",
    )
    build_graph_store(tmp_path / "chunks.sqlite3", tmp_path / "graph.sqlite3", log_every=0)
    return ChunkStore(tmp_path / "chunks.sqlite3"), KnowledgeGraph.load(tmp_path / "graph.sqlite3")


class VectorStore:
    """The question as asked finds only an agency rule; 제26조 sits at 0.38 similarity."""

    def __init__(self, store):
        self.store = store
        self.measured = []

    def embed(self, query):
        return [1.0]

    def search_by_vector(self, vector, top_k, authority_types=None):
        if authority_types != ("administrative_rule",):
            return []
        return [{**self.get([RULE_ID])[0], "distance": 0.5}]

    def distances(self, vector, ids):
        self.measured.append(list(ids))
        return {chunk_id: 0.62 for chunk_id in ids}

    def get(self, ids):
        return [{"id": r["id"], "text": r["text"], "metadata": r["metadata"]} for r in self.store.get(ids)]


def _body(prompt: str, number: int) -> str:
    """The first words of excerpt [number]'s body in a source check prompt."""
    excerpt = prompt.split(f"[{number}] ", 1)[1]
    return excerpt.split("\n")[1][:20]


class Client(FakeClaude):
    """Web search names web_text; the source check answers each call from readings."""

    def __init__(self, web_text, readings, web_error=None):
        self.readings = list(readings)
        self.read_calls = 0
        self.read_prompts = []
        self.web_calls = 0

        def answer(kwargs):
            if kwargs.get("tools"):
                assert kwargs["tools"][0]["name"] == "web_search"
                self.web_calls += 1
                if web_error:
                    raise web_error
                return web_text
            return "해고하려면 30일 전에 예고해야 합니다 [1]."

        def read(kwargs):
            prompt = user_text(kwargs)
            self.read_calls += 1
            self.read_prompts.append(prompt)
            # Each pick quotes its excerpt's body, as the reader must (verify.py).
            return json.dumps({"supporting": [{"n": n, "quote": _body(prompt, n)} for n in self.readings.pop(0)]})

        super().__init__(answer=answer, other=read)


def _orchestrator(tmp_path, client, verify_sources=True):
    store, graph = _stores(tmp_path)
    vector_store = VectorStore(store)
    settings = replace(get_settings(), web_search_enabled=True, question_rewrite=False, verify_sources=verify_sources,
                       trust_threshold=0.45)
    return LegalOrchestrator(settings, client, vector_store, graph, store), vector_store


def test_an_article_the_web_names_is_answered_from_the_data_once_the_reader_confirms_it(tmp_path):
    # First reading: the agency rule does not answer. After the web names 제26조 the
    # sources are read again, and 제26조 (now source 1) does.
    client = Client("「근로기준법」 제26조에 따라 30일 전에 예고해야 합니다. https://example.org", [[], [1]])
    orchestrator, vector_store = _orchestrator(tmp_path, client)

    result = orchestrator.query(QUESTION)

    assert result["status"] == "ANSWERED"
    assert result["trust"]["confirmed_article"] is True
    assert result["trust_score"] >= 0.6
    assert vector_store.measured == [[NOTICE_ID]]
    assert client.read_calls == 2
    web = next(c for c in result["citations"] if c["chunk_id"] == NOTICE_ID)
    assert web["found_by"] == "web"
    assert web["number"] == 1
    # The web text itself never becomes a source.
    assert all(c["authority_type"] != "web" for c in result["citations"])
    step = next(s for s in result["trajectory"] if s["step"] == "web_search")
    assert step == {"step": "web_search", "named_articles": ["근로기준법 제26조"], "new_result_count": 1}


def test_an_article_the_reader_does_not_confirm_stays_low_confidence(tmp_path):
    client = Client("「근로기준법」 제26조", [[], []])
    orchestrator, _ = _orchestrator(tmp_path, client)

    result = orchestrator.query(QUESTION)

    assert result["status"] == "ANSWERED" and result["low_confidence"] is True
    assert client.read_calls == 2
    assert client.web_calls == 1


def test_a_web_answer_naming_nothing_in_the_data_changes_nothing(tmp_path):
    client = Client("「우주이민 특별법」 제5조를 보세요.", [[]])
    orchestrator, vector_store = _orchestrator(tmp_path, client)

    result = orchestrator.query(QUESTION)

    assert result["status"] == "ANSWERED" and result["low_confidence"] is True
    assert client.read_calls == 1  # no new source, no second reading
    assert vector_store.measured == []


def test_a_failed_web_search_answers_with_a_warning_instead_of_failing(tmp_path):
    client = Client("", [[]], web_error=RuntimeError("network"))
    orchestrator, _ = _orchestrator(tmp_path, client)

    result = orchestrator.query(QUESTION)

    assert result["status"] == "ANSWERED" and result["low_confidence"] is True
    assert {"step": "web_search", "error_type": "RuntimeError"} in result["trajectory"]


def test_the_second_reading_reads_web_articles_first_when_guessed_ones_fill_its_places(tmp_path):
    # Ten guessed articles (as an issue's articles plus the rewording's), all as far
    # from the question as 제26조 found as the law's closest article
    # (retrieval.scoped_results), leave 제26조 past the reader's ten places
    # (Retrieval.for_reading, verify.MAX_SOURCES). The web's 제26조 must still be
    # read, as source 1.
    client = Client("「근로기준법」 제26조", [[], [1]])
    orchestrator, _ = _orchestrator(tmp_path, client)

    result = orchestrator.query(QUESTION, articles=[f"근로기준법 {article}" for article in OTHER_ARTICLES])

    assert "제26조" not in client.read_prompts[0]
    assert client.read_prompts[1].startswith(f"질문: {QUESTION}\n\n발췌:\n[1] 근로기준법 제26조")
    assert result["status"] == "ANSWERED"
    assert result["trust"]["confirmed_article"] is True


def test_web_articles_add_nothing_without_a_reading_to_confirm_them(tmp_path):
    # The web article sits closer to the question (0.38) than the agency rule (0.50),
    # but with the source check off nothing confirms it, so the score stays as it was.
    client = Client("「근로기준법」 제26조", [])
    orchestrator, _ = _orchestrator(tmp_path, client, verify_sources=False)

    result = orchestrator.query(QUESTION)

    assessments = [step for step in result["trajectory"] if step["step"] == "trust_assessment"]
    assert len(assessments) == 2
    assert assessments[0]["trust_score"] == assessments[1]["trust_score"]
    assert result["status"] == "ANSWERED" and result["low_confidence"] is True
    assert client.read_calls == 0
