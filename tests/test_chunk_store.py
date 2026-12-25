from legal_agentic_rag.chunk_store import ChunkStore, build_chunk_store, chunk_body


def _chunk(chunk_id, text, title="예시 법률", article="", source_path="law.md"):
    return {
        "id": chunk_id,
        "text": text,
        "metadata": {
            "document_id": f"doc:{source_path}",
            "document_title": title,
            "authority_type": "statute",
            "source_path": source_path,
            "article_number": article,
        },
    }


def test_chunk_body_strips_heading_line():
    assert chunk_body("##### 제1조\n\n내용입니다.") == "내용입니다."
    assert chunk_body("# 제목만") == ""
    assert chunk_body("머리말 없는 본문") == "머리말 없는 본문"


def test_build_chunk_store_flags_short_and_duplicate_bodies(tmp_path):
    body = "이 법은 근로조건의 기준을 정함으로써 근로자의 기본적 생활을 보장한다."
    path = tmp_path / "chunks.sqlite3"
    count = build_chunk_store(
        [
            _chunk("a", f"##### 제1조\n{body}", article="제1조"),
            _chunk("b", f"##### 제1조\n{body}", article="제1조", source_path="copy.md"),
            _chunk("c", "# 예시 법률"),
            _chunk("a", "중복 ID는 무시된다", article="제9조"),
        ],
        path,
    )

    store = ChunkStore(path)
    records = {record["id"]: record for record in store.get(["c", "b", "a", "missing"])}

    assert count == 3
    assert records["a"]["duplicate_of"] is None
    assert records["b"]["duplicate_of"] == "a"
    assert records["c"]["is_short"] is True
    assert [record["id"] for record in store.get(["b", "a"])] == ["b", "a"]


def test_chunk_store_finds_articles_and_documents(tmp_path):
    path = tmp_path / "chunks.sqlite3"
    build_chunk_store(
        [
            _chunk("a1", "##### 제26조\n해고 예고 본문입니다. 충분히 긴 문장입니다.", article="제26조"),
            _chunk("a2", "##### 제26조\n둘째 부분입니다. 충분히 긴 문장입니다.", article="제26조"),
            _chunk("p1", "# 판례", title="손해배상", source_path="case.md"),
        ],
        path,
    )
    store = ChunkStore(path)

    assert [r["id"] for r in store.find_article("예시 법률", "제26조")] == ["a1", "a2"]
    assert store.find_article("예시 법률", "제99조") == []
    assert [r["id"] for r in store.find_by_source_path("case.md")] == ["p1"]


def test_build_chunk_store_writes_stats_per_source_type(tmp_path):
    def chunk(chunk_id, document_id, authority_type, effective_date):
        return {
            "id": chunk_id,
            "text": f"##### 제1조\n{'본문 ' * 10}{chunk_id}",
            "metadata": {
                "document_id": document_id,
                "document_title": document_id,
                "authority_type": authority_type,
                "source_path": f"{document_id}.md",
                "article_number": "제1조",
                "effective_date": effective_date,
            },
        }

    build_chunk_store(
        [
            chunk("a", "민법", "statute", "2025-01-31"),
            chunk("b", "민법", "statute", "2025-01-31"),
            chunk("c", "형법", "statute", "2999-01-01"),  # not in force yet
            chunk("d", "판결", "precedent", ""),
        ],
        tmp_path / "chunks.sqlite3",
    )

    stats = {row["authority_type"]: row for row in ChunkStore(tmp_path / "chunks.sqlite3").stats()}

    assert (stats["statute"]["documents"], stats["statute"]["chunks"]) == (2, 3)
    assert stats["statute"]["latest_effective_date"] == "2025-01-31"
    assert stats["precedent"]["documents"] == 1


def test_existing_returns_only_ids_in_the_store(tmp_path):
    from legal_agentic_rag.chunk_store import ChunkStore, build_chunk_store

    chunk = {
        "id": "aa" * 32,
        "text": "##### 제1조\n이 법은 근로조건의 기준을 정함을 목적으로 한다.",
        "metadata": {"document_id": "d", "document_title": "근로기준법", "authority_type": "statute", "source_path": "a.md"},
    }
    build_chunk_store([chunk], tmp_path / "chunks.sqlite3")
    assert ChunkStore(tmp_path / "chunks.sqlite3").existing(["aa" * 32, "bb" * 32]) == {"aa" * 32}
