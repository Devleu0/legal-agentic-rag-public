"""End to end on a small corpus: the rewording names the wrong article of the right law,
the law's closest article is found, the reader confirms it, and the answer is written
from it with the screen's numbering."""

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from legal_agentic_rag.chunk_store import ChunkStore, build_chunk_store
from legal_agentic_rag.config import get_settings
from legal_agentic_rag.graph import KnowledgeGraph, build_graph_store
from legal_agentic_rag.orchestrator import LegalOrchestrator
from claude_fake import FakeClaude, user_text

QUESTION = "수습 기간에는 최저임금보다 적게 줘도 되나요?"
WAGE_5, WAGE_6, WAGE_7, RULE = "a5" * 32, "a6" * 32, "a7" * 32, "cc" * 32


def _chunk(chunk_id, title, article, text, authority_type="statute"):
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


def _stores(tmp_path: Path):
    build_chunk_store(
        [
            _chunk(WAGE_5, "최저임금법", "제5조", "##### 제5조 (최저임금액)\n1년 이상의 기간을 정하여 근로계약을 체결하고 수습 중에 있는 근로자로서 수습을 시작한 날부터 3개월 이내인 사람에 대하여는 대통령령으로 정하는 바에 따라 다른 금액으로 정할 수 있다."),
            _chunk(WAGE_6, "최저임금법", "제6조", "##### 제6조 (최저임금의 효력)\n사용자는 최저임금의 적용을 받는 근로자에게 최저임금액 이상의 임금을 지급하여야 한다. 별표 1에 따른다."),
            _chunk(WAGE_7, "최저임금법", "제7조", "##### 제7조 (최저임금의 적용 제외)\n정신장애나 신체장애로 근로능력이 현저히 낮은 사람으로서 고용노동부장관의 인가를 받은 사람은 적용하지 아니한다."),
            _chunk(RULE, "어느 기관 수습 규정", "제3조", "##### 제3조 (수습)\n수습 직원의 수습 기간은 3개월로 하고, 수습 기간 중 보수는 따로 정한다.", "administrative_rule"),
        ],
        tmp_path / "chunks.sqlite3",
    )
    build_graph_store(tmp_path / "chunks.sqlite3", tmp_path / "graph.sqlite3", log_every=0)
    return ChunkStore(tmp_path / "chunks.sqlite3"), KnowledgeGraph.load(tmp_path / "graph.sqlite3")


class VectorStore:
    """The question finds only the agency rule; the rewording's vector is [0, 1]."""

    def __init__(self, store):
        self.store = store
        self.measured = []

    def embed(self, query):
        return [1.0, 0.0] if query == QUESTION else [0.0, 1.0]

    def search_by_vector(self, vector, top_k, authority_types=None, regions=None):
        if authority_types != ("administrative_rule",):
            return []
        return [{**self.get([RULE])[0], "distance": 0.45}]

    def distances(self, vector, ids):
        self.measured.append((vector, list(ids)))
        if vector == [0.0, 1.0]:  # to the rewording: 제5조 closest, then 제7조
            return {i: {WAGE_5: 0.20, WAGE_7: 0.55, WAGE_6: 0.40}[i] for i in ids}
        return {i: {WAGE_5: 0.58, WAGE_6: 0.56, WAGE_7: 0.66}.get(i, 0.7) for i in ids}

    def get(self, ids):
        return [{"id": r["id"], "text": r["text"], "metadata": r["metadata"]} for r in self.store.get(ids)]


class Client(FakeClaude):
    def __init__(self):
        self.answer_inputs = []
        self.read_prompts = []
        self.models = []

        def answer(kwargs):
            self.models.append(kwargs["model"])
            self.answer_inputs.append(user_text(kwargs))
            return "수습 중에는 다른 금액으로 정할 수 있습니다[2]. 다만 최저임금액 이상을 지급해야 합니다[1]."

        def other(kwargs):
            self.models.append(kwargs["model"])
            prompt = user_text(kwargs)
            if kwargs["system"].startswith("당신은 한국 법률 검색 보조입니다"):
                return json.dumps({"query": "수습 근로자의 최저임금액 감액", "laws": ["최저임금법"], "articles": ["최저임금법 제6조"]})
            self.read_prompts.append(prompt)
            # Confirm the excerpt that holds 제5조's sentence, whichever number it has.
            number = next(n for n in range(1, 11) if f"[{n}] 최저임금법 제5조" in prompt)
            return json.dumps({"supporting": [{"n": number, "quote": "수습을 시작한 날부터 3개월 이내인 사람에 대하여는 대통령령으로 정하는 바에 따라 다른 금액으로 정할 수 있다."}]})

        super().__init__(answer=answer, other=other)


def test_the_right_article_of_the_guessed_law_is_found_confirmed_and_answered_from(tmp_path):
    store, graph = _stores(tmp_path)
    client = Client()
    settings = replace(
        get_settings(), web_search_enabled=False, question_rewrite=True, verify_sources=True, trust_threshold=0.45,
        chat_model="claude-chat", answer_model="claude-answer", verify_model="claude-verify", answer_extra_sources=1,
    )
    orchestrator = LegalOrchestrator(settings, client, VectorStore(store), graph, store)

    result = orchestrator.query(QUESTION)

    search = next(step for step in result["trajectory"] if step["step"] == "dual_search")
    assert search["guessed_result_count"] == 1 and search["scoped_result_count"] == 2
    assert search["interpretation"]["laws"] == ["최저임금법"]
    # Sources on screen: guessed 제6조, then the law's closest 제5조 and 제7조, then the rule.
    assert [(c["article_number"], c["found_by"]) for c in result["citations"]] == [
        ("제6조", "guessed"), ("제5조", "scoped"), ("제7조", "scoped"), ("제3조", "vector")
    ]
    assert result["status"] == "ANSWERED"
    assert result["trust"]["confirmed_article"] is True and result["trust_score"] >= 0.6
    # The reader saw the law's articles; the answer saw 제5조 (confirmed) and 제6조 (first other).
    assert client.models == ["claude-chat", "claude-verify", "claude-answer"]
    prompt = client.answer_inputs[0]
    assert "[1] 최저임금법 제6조" in prompt and "[2] (검토 완료) 최저임금법 제5조" in prompt and "제7조" not in prompt
    assert "별표 1의 내용(표·기준·금액)은 근거에 들어 있지 않습니다" in prompt
    # Markers written over that list are mapped to the screen's numbers.
    assert result["answer"] == "수습 중에는 다른 금액으로 정할 수 있습니다[2]. 다만 최저임금액 이상을 지급해야 합니다[1]."
    assert [c["number"] for c in result["citations"] if c["cited_in_answer"]] == [1, 2]
    assert [c["number"] for c in result["citations"] if c["verified"]] == [2]
    assert result["citations"][0]["annexes"] == ["별표 1"]
    assert result["citations"][1]["quote"].startswith("수습을 시작한 날부터")
