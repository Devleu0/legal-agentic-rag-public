from pathlib import Path

from legal_agentic_rag.chunk_store import ChunkStore, build_chunk_store
from legal_agentic_rag.graph import KnowledgeGraph, build_graph_store
from legal_agentic_rag.retrieval import Retrieval, retrieve, search_groups, split_search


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


class FakeStore:
    def __init__(self, store):
        self.store = store

    def get(self, ids):
        return [{"id": r["id"], "text": r["text"], "metadata": r["metadata"]} for r in self.store.get(ids)]


def test_retrieve_puts_named_articles_first_and_flags_unknown_laws(tmp_path: Path):
    civil_750 = _chunk("aa" * 32, "민법", "제750조", "##### 제750조 (불법행위의 내용)\n고의 또는 과실로 인한 위법행위로 손해를 가한 자는 배상할 책임이 있다.")
    civil_751 = _chunk("bb" * 32, "민법", "제751조", "##### 제751조\n제750조의 경우에 정신상 고통을 가한 자도 배상한다.")
    build_chunk_store([civil_750, civil_751], tmp_path / "chunks.sqlite3")
    build_graph_store(tmp_path / "chunks.sqlite3", tmp_path / "graph.sqlite3", log_every=0)
    store = ChunkStore(tmp_path / "chunks.sqlite3")
    graph = KnowledgeGraph.load(tmp_path / "graph.sqlite3")
    vector_hit = {**FakeStore(store).get([civil_751["id"]])[0], "distance": 0.4}

    retrieval = retrieve(
        "민법 제750조와 우주이민 특별법 제5조",
        lambda k, types: [vector_hit] if types == ("statute",) else [],
        FakeStore(store),
        graph,
        store,
    )

    assert [r["id"] for r in retrieval.article_results] == [civil_750["id"]]
    assert retrieval.unknown_laws == ["특별법"]
    assert [s["id"] for s in retrieval.sources()] == [civil_750["id"], civil_751["id"]]
    assert retrieval.graph_results == []  # 751 cites 750, already in the results


def test_split_search_gives_each_source_group_its_quota_and_merges_by_distance():
    calls = []

    def search(k, types):
        calls.append((types, k))
        return [{"id": f"{types[0]}-{i}", "distance": 0.1 * len(calls) + 0.01 * i} for i in range(k)]

    results = split_search(search, top_k=5)

    assert calls == [(("statute",), 5), (("precedent",), 3), (("administrative_rule",), 2)]
    assert len(results) == 10
    assert [r["distance"] for r in results] == sorted(r["distance"] for r in results)


def test_ordinances_are_searched_only_for_questions_about_a_local_government():
    assert ("ordinance",) not in [types for types, _ in search_groups("집주인이 보증금을 안 돌려줘요")]
    assert ("ordinance",) in [types for types, _ in search_groups("파주에서 통ㆍ리장은 어떤 의무가 있나요?")]
    assert ("ordinance",) in [types for types, _ in search_groups("주민 의무를 부과하는 조례를 만들려면?")]


def test_rewording_and_guessed_articles_are_ranked_by_distance_to_the_question(tmp_path: Path):
    notice = _chunk("aa" * 32, "근로기준법", "제26조", "##### 제26조 (해고의 예고)\n사용자는 근로자를 해고하려면 적어도 30일 전에 예고를 하여야 한다.")
    remedy = _chunk("bb" * 32, "근로기준법", "제28조", "##### 제28조 (부당해고등의 구제신청)\n사용자가 근로자에게 부당해고등을 하면 노동위원회에 구제를 신청할 수 있다.")
    rule = _chunk("cc" * 32, "어느 기관 당직 규정", "제15조", "##### 제15조 (당직)\n당직 근무자는 미리 알려야 한다. 당직 근무 순서는 따로 정한다.", "administrative_rule")
    build_chunk_store([notice, remedy, rule], tmp_path / "chunks.sqlite3")
    build_graph_store(tmp_path / "chunks.sqlite3", tmp_path / "graph.sqlite3", log_every=0)
    store = ChunkStore(tmp_path / "chunks.sqlite3")
    graph = KnowledgeGraph.load(tmp_path / "graph.sqlite3")
    hit = lambda chunk, distance: {**FakeStore(store).get([chunk["id"]])[0], "distance": distance}
    # The question as asked only finds the agency rule; its rewording finds 제28조.
    asked = {("administrative_rule",): [hit(rule, 0.45)]}
    reworded = {("statute",): [hit(remedy, 0.20)]}
    measured = {remedy["id"]: 0.40, notice["id"]: 0.35}

    retrieval = retrieve(
        "회사가 해고하려면 며칠 전에 알려야 하나요?",
        lambda k, types: asked.get(types, []),
        FakeStore(store),
        graph,
        store,
        rewritten=lambda k, types: reworded.get(types, []),
        guessed_articles=["근로기준법 제26조", "없는법 제1조"],
        distances=lambda ids: {i: measured[i] for i in ids if i in measured},
    )

    assert retrieval.article_results == []  # guesses are not what the person typed
    assert [(r["id"], r["distance"]) for r in retrieval.guessed_results] == [(notice["id"], 0.35)]
    # The reworded hit is re-measured against the question (0.40, not 0.20).
    assert [(r["id"], r["distance"]) for r in retrieval.vector_results] == [(remedy["id"], 0.40), (rule["id"], 0.45)]
    assert [r["id"] for r in retrieval.ranked()] == [notice["id"], remedy["id"], rule["id"]]


def test_the_closest_articles_of_a_named_law_are_candidates_when_the_guess_misses(tmp_path: Path):
    # The rewording guesses 최저임금법 제6조; the answer is 제5조. Ranked against the
    # rewording, 제5조 (수습 근로자의 최저임금액) is the law's closest article and becomes a candidate.
    wage_5 = _chunk("aa" * 32, "최저임금법", "제5조", "##### 제5조 (최저임금액)\n1년 이상 계약한 수습 중인 근로자는 3개월 동안 다른 금액을 정할 수 있다.")
    wage_6 = _chunk("bb" * 32, "최저임금법", "제6조", "##### 제6조 (최저임금의 효력)\n사용자는 최저임금의 적용을 받는 근로자에게 최저임금액 이상의 임금을 지급하여야 한다.")
    wage_7 = _chunk("cc" * 32, "최저임금법", "제7조", "##### 제7조 (최저임금의 적용 제외)\n정신장애나 신체장애로 근로능력이 현저히 낮은 사람은 적용하지 아니한다.")
    other = _chunk("dd" * 32, "근로기준법", "제26조", "##### 제26조 (해고의 예고)\n사용자는 근로자를 해고하려면 적어도 30일 전에 예고를 하여야 한다.")
    build_chunk_store([wage_5, wage_6, wage_7, other], tmp_path / "chunks.sqlite3")
    build_graph_store(tmp_path / "chunks.sqlite3", tmp_path / "graph.sqlite3", log_every=0)
    store = ChunkStore(tmp_path / "chunks.sqlite3")
    graph = KnowledgeGraph.load(tmp_path / "graph.sqlite3")
    to_rewording = {wage_5["id"]: 0.20, wage_7["id"]: 0.50}
    to_question = {wage_6["id"]: 0.42, wage_5["id"]: 0.45, wage_7["id"]: 0.60}
    ranked = []

    retrieval = retrieve(
        "수습 기간에는 최저임금보다 적게 줘도 되나요?",
        lambda k, types: [],
        FakeStore(store),
        graph,
        store,
        guessed_articles=["최저임금법 제6조"],
        distances=lambda ids: {i: to_question[i] for i in ids if i in to_question},
        rewording_distances=lambda ids: (ranked.append(list(ids)), {i: to_rewording[i] for i in ids if i in to_rewording})[1],
    )

    # The guessed article is excluded from the law's ranking; the other law is not searched.
    assert ranked == [[wage_5["id"], wage_7["id"]]]
    assert [r["id"] for r in retrieval.guessed_results] == [wage_6["id"]]
    assert [(r["id"], r["distance"]) for r in retrieval.scoped_results] == [(wage_5["id"], 0.45), (wage_7["id"], 0.60)]
    assert [s["id"] for s in retrieval.sources()] == [wage_6["id"], wage_5["id"], wage_7["id"]]
    assert [r["id"] for r in retrieval.pointed()] == [wage_6["id"], wage_5["id"], wage_7["id"]]


def test_laws_the_rewording_named_are_searched_too_and_at_most_four_articles_kept(tmp_path: Path):
    from legal_agentic_rag.retrieval import MAX_SCOPED_RESULTS, law_titles

    chunks = [
        _chunk(f"{i:02x}" * 32, "남녀고용평등과 일ㆍ가정 양립 지원에 관한 법률", f"제{i}조", f"##### 제{i}조 (조문 {i})\n이 조문은 {i}번째 조문으로, 짧은 본문으로 걸러지지 않도록 충분히 긴 본문을 가진다.")
        for i in range(1, 8)
    ]
    build_chunk_store(chunks, tmp_path / "chunks.sqlite3")
    build_graph_store(tmp_path / "chunks.sqlite3", tmp_path / "graph.sqlite3", log_every=0)
    store = ChunkStore(tmp_path / "chunks.sqlite3")
    graph = KnowledgeGraph.load(tmp_path / "graph.sqlite3")

    assert law_titles(["「남녀고용평등과 일·가정 양립 지원에 관한 법률」", "없는 법"], graph) == [chunks[0]["metadata"]["document_title"]]

    retrieval = retrieve(
        "아빠도 육아휴직을 쓸 수 있나요?",
        lambda k, types: [],
        FakeStore(store),
        graph,
        store,
        laws=["남녀고용평등과 일·가정 양립 지원에 관한 법률"],
        distances=lambda ids: {i: 0.5 for i in ids},
        rewording_distances=lambda ids: {i: 0.1 * (int(i[:2], 16)) for i in ids},
    )

    assert [r["metadata"]["article_number"] for r in retrieval.scoped_results] == [f"제{i}조" for i in range(1, MAX_SCOPED_RESULTS + 1)]
    assert retrieval.guessed_results == []


def test_the_reader_gets_web_articles_then_the_closest_pointed_ones_then_the_hits():
    from legal_agentic_rag.retrieval import Retrieval

    def hit(i, distance):
        return {"id": f"s{i}", "text": "", "metadata": {"authority_type": "statute"}, "distance": distance}

    retrieval = Retrieval(
        article_results=[hit(1, 0.0)],
        guessed_results=[hit(2, 0.50), hit(3, 0.30)],
        scoped_results=[hit(4, 0.40), hit(5, 0.70)],
        web_results=[hit(6, 0.45)],
        vector_results=[hit(7, 0.35), hit(8, 0.60)],
        graph_results=[{"id": "s9", "text": "", "metadata": {}}],
    )

    # Screen order stays as numbered; the reader's order puts the web first, the pointed
    # by distance (at most max_pointed), the hits, then the pointed left over.
    assert [s["id"] for s in retrieval.sources()] == [f"s{i}" for i in range(1, 10)]
    assert [s["id"] for s in retrieval.for_reading()] == ["s6", "s1", "s3", "s4", "s2", "s5", "s7", "s8", "s9"]
    assert [s["id"] for s in retrieval.for_reading(max_pointed=3)] == ["s6", "s1", "s3", "s4", "s7", "s8", "s9", "s2", "s5"]


def test_the_precedent_closest_to_the_rewording_is_kept_and_read_early(tmp_path: Path):
    """A long 甲·乙 story sits far from its precedent; the rewording sits close. Capped by
    distance to the question, the precedent was dropped (KLAC-249, -224, -197)."""
    statute = _chunk("aa" * 32, "민법", "제618조", "##### 제618조 (임대차의 의의)\n임대차는 당사자 일방이 상대방에게 목적물을 사용, 수익하게 할 것을 약정한다.")
    asked = [_chunk(f"{i:02x}" * 32, f"판례{i}", "", f"질문과 낱말이 비슷한 판례 {i}", "precedent") for i in (1, 2, 3)]
    answer = _chunk("dd" * 32, "대법원 2012다36661", "", "제권판결 취소의 소에 수표금 청구를 병합할 수 없다.", "precedent")
    build_chunk_store([statute, *asked, answer], tmp_path / "chunks.sqlite3")
    build_graph_store(tmp_path / "chunks.sqlite3", tmp_path / "graph.sqlite3", log_every=0)
    store = ChunkStore(tmp_path / "chunks.sqlite3")
    graph = KnowledgeGraph.load(tmp_path / "graph.sqlite3")
    hit = lambda chunk, distance: {**FakeStore(store).get([chunk["id"]])[0], "distance": distance}
    by_question = {("statute",): [hit(statute, 0.30)], ("precedent",): [hit(c, 0.40 + i / 100) for i, c in enumerate(asked)]}
    by_rewording = {("precedent",): [hit(answer, 0.10)]}

    retrieval = retrieve(
        "甲은 乙을 상대로 … 수표금을 청구할 수 있나요?",
        lambda k, types: by_question.get(types, []),
        FakeStore(store),
        graph,
        store,
        rewritten=lambda k, types: by_rewording.get(types, []),
        distances=lambda ids: {i: 0.60 for i in ids},
    )

    assert answer["id"] not in {r["id"] for r in retrieval.vector_results}  # the cap still drops it
    assert [r["id"] for r in retrieval.reworded_results] == [answer["id"]]
    assert answer["id"] in {s["id"] for s in retrieval.sources()}
    # Read before the hits the question found: within the reader's ten.
    reading = [s["id"] for s in retrieval.for_reading()]
    assert reading.index(answer["id"]) < reading.index(asked[0]["id"])


def test_the_rewording_search_keeps_one_chunk_per_case(tmp_path: Path):
    """Chunks of one case would otherwise fill the places meant for distinct precedents."""
    statute = _chunk("aa" * 32, "민법", "제618조", "##### 제618조 (임대차의 의의)\n임대차는 ...")
    first = [_chunk(f"{i:02x}" * 32, "판례A", "", f"판례A 부분 {i}", "precedent") for i in (1, 2, 3)]
    other = _chunk("dd" * 32, "판례B", "", "판례B", "precedent")
    build_chunk_store([statute, *first, other], tmp_path / "chunks.sqlite3")
    build_graph_store(tmp_path / "chunks.sqlite3", tmp_path / "graph.sqlite3", log_every=0)
    store = ChunkStore(tmp_path / "chunks.sqlite3")
    graph = KnowledgeGraph.load(tmp_path / "graph.sqlite3")
    hit = lambda chunk, distance: {**FakeStore(store).get([chunk["id"]])[0], "distance": distance}
    by_rewording = {("precedent",): [hit(c, 0.10 + i / 100) for i, c in enumerate([*first, other])]}

    retrieval = retrieve(
        "甲은 乙에게 …",
        lambda k, types: {("statute",): [hit(statute, 0.30)]}.get(types, []),
        FakeStore(store),
        graph,
        store,
        rewritten=lambda k, types: by_rewording.get(types, [])[:k],
        distances=lambda ids: {i: 0.60 for i in ids},
    )

    reworded = [r["id"] for r in retrieval.reworded_results]
    assert other["id"] in reworded
    assert len([i for i in reworded if i in {c["id"] for c in first}]) <= 1


def test_the_answer_also_gets_the_closest_search_hit_precedents():
    """A precedent found by the ordinary search sits after the statutes on screen, past the
    answer's few extra sources (KLAC-075): up to three cases go to the answer besides
    those closest to the rewording, one chunk per case, closest first."""
    def hit(id_, kind, case, distance):
        return {"id": id_, "distance": distance, "metadata": {"authority_type": kind, "document_id": case}}

    reworded = [hit("r1", "precedent", "caseR", 0.2)]
    vector = [
        hit("s1", "statute", "law", 0.1),
        hit("p4", "precedent", "caseD", 0.5),
        hit("p1", "precedent", "caseA", 0.3),
        hit("p1b", "precedent", "caseA", 0.31),
        hit("pr", "precedent", "caseR", 0.32),
        hit("p2", "precedent", "caseB", 0.4),
        hit("p3", "precedent", "caseC", 0.45),
    ]
    retrieval = Retrieval(vector_results=vector, reworded_results=reworded)

    assert retrieval.answer_precedents() == ["r1", "p1", "p2", "p3"]
