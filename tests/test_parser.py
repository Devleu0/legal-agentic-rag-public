import hashlib
from pathlib import Path

from legal_agentic_rag.parser import iter_markdown_files, parse_markdown_file


def test_parse_markdown_extracts_metadata_and_articles(tmp_path: Path):
    raw_root = tmp_path / "raw"
    document_dir = raw_root / "legalize-kr-main" / "sample"
    document_dir.mkdir(parents=True)
    path = document_dir / "sample.md"
    path.write_text(
        "---\n"
        "제목: 예시 법률\n"
        "시행일자: 2024-01-01\n"
        "---\n"
        "# 예시 법률\n"
        "##### 제1조 (목적)\n"
        "목적 내용입니다.\n"
        "##### 제2조(적용)\n"
        "제1조에 따른다.\n",
        encoding="utf-8",
    )

    chunks = parse_markdown_file(path, raw_root)

    assert len(chunks) == 2
    assert chunks[0].metadata["document_title"] == "예시 법률"
    assert chunks[0].metadata["effective_date"] == "2024-01-01"
    assert chunks[0].metadata["authority_type"] == "statute"
    assert chunks[0].metadata["article_number"] == "제1조"
    assert chunks[1].metadata["article_number"] == "제2조"


def test_iter_markdown_files_deduplicates_resolved_paths(tmp_path: Path, monkeypatch):
    raw_root = tmp_path / "raw"
    raw_root.mkdir()
    markdown_path = raw_root / "duplicate.md"
    markdown_path.write_text("# example", encoding="utf-8")
    original_rglob = Path.rglob

    def duplicate_rglob(path: Path, pattern: str):
        if path == raw_root:
            return iter((markdown_path, markdown_path))
        return original_rglob(path, pattern)

    monkeypatch.setattr(Path, "rglob", duplicate_rglob)

    assert list(iter_markdown_files(raw_root)) == [markdown_path]


def test_section_path_names_the_division_without_changing_chunk_ids(tmp_path: Path):
    raw_root = tmp_path / "raw"
    document_dir = raw_root / "legalize-kr-main"
    document_dir.mkdir(parents=True)
    path = document_dir / "civil.md"
    body = (
        "# 민법\n"
        "# 제3편 채권\n"
        "## 제5장 불법행위\n"
        "##### 제750조 (불법행위의 내용)\n고의 또는 과실로 인한 위법행위\n"
        "# 제4편 친족 <개정 2005.3.31>\n"
        "## 제1장 총칙\n"
        "### 제9절의2 여행계약 <신설 2015.2.3>\n"
        "##### 제767조 (친족의 정의)\n배우자, 혈족 및 인척\n"
    )
    path.write_text("---\n제목: 민법\n---\n" + body, encoding="utf-8")

    chunks = {chunk.metadata.get("article_number"): chunk for chunk in parse_markdown_file(path, raw_root)}

    assert chunks["제750조"].metadata["section_path"] == "제3편 채권 › 제5장 불법행위"
    assert chunks["제767조"].metadata["section_path"] == "제4편 친족 › 제1장 총칙 › 제9절의2 여행계약"
    document_id = chunks["제750조"].metadata["document_id"]
    assert chunks["제750조"].id == hashlib.sha256(f"{document_id}:제750조".encode()).hexdigest()


def test_a_file_with_only_a_title_heading_is_parsed_not_skipped(tmp_path: Path):
    from legal_agentic_rag.parser import parse_markdown_file

    path = tmp_path / "legalize-kr-main" / "빈법" / "법률.md"
    path.parent.mkdir(parents=True)
    path.write_text("# 빈법\n", encoding="utf-8")

    chunks = parse_markdown_file(path, tmp_path)

    assert [chunk.metadata.get("section_path", "") for chunk in chunks] == [""]
