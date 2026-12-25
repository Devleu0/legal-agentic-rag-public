from datetime import date

from legal_agentic_rag.article_dates import (
    article_refs,
    build,
    commencement,
    commencement_day,
    document_dates,
)
from legal_agentic_rag.chunk_store import ChunkStore, build_chunk_store

PROMULGATED = date(2026, 4, 7)


def _law(published: str, effective: str, articles: str, supplements: str) -> str:
    return (
        f"---\n제목: 예시법\n공포일자: {published}\n시행일자: {effective}\n---\n\n# 예시법\n\n"
        f"{articles}\n\n## 부칙\n\n{supplements}\n"
    )


def test_a_period_after_promulgation_starts_the_day_after_it_ends():
    # 근로기준법 법률 제16270호, 2019.1.15 공포, 6개월: in force from 2019.7.16.
    assert commencement_day("공포 후 6개월이 경과한 날부터", date(2019, 1, 15)) == date(2019, 7, 16)
    assert commencement_day("공포 후 1년이 경과한 날부터", date(2026, 9, 8)) == date(2027, 9, 9)
    assert commencement_day("공포 후 30일이 경과한 날부터", date(2026, 1, 1)) == date(2026, 2, 1)
    assert commencement_day("공포한 날부터", PROMULGATED) == PROMULGATED
    assert commencement_day("2027년 1월 1일부터", PROMULGATED) == date(2027, 1, 1)
    assert commencement_day("대통령령으로 정하는 날부터", PROMULGATED) is None


def test_article_refs_expand_ranges_and_skip_the_supplements_own():
    refs = article_refs("제13조, 제11장의 제목, 제103조부터 제105조까지, 제44조의4, 제110조제1호 및 부칙 제16조제24항의 개정")
    assert refs == {"제13조": False, "제103조": False, "제104조": False, "제105조": False, "제44조의4": False, "제110조": True}
    assert article_refs("제15조제1항 후단, 제46조(제1항의 개정규정에 관한 부분은 제외한다), 제34조 단서") == {
        "제15조": True,
        "제46조": True,
        "제34조": True,
    }
    assert article_refs("법률 제20592호 약사법 일부개정법률 제47조의3제4항의 개정규정") == {}


def test_an_exception_for_part_of_an_article_never_starts_the_rest_early():
    # 해운법: only "제15조제1항 후단" starts early; the rest of 제15조 waits for 2027-01-01.
    text = (
        "이 법은 2027년 1월 1일부터 시행한다. 다만, 제5조제1항 및 제15조제1항 후단의 개정규정은 공포한 날부터 "
        "시행하고, 제20조제2항의 개정규정은 2028년 1월 1일부터 시행한다."
    )
    base, exceptions = commencement(text, PROMULGATED)
    assert base == date(2027, 1, 1)
    assert exceptions == {"제5조": date(2027, 1, 1), "제15조": date(2027, 1, 1), "제20조": date(2028, 1, 1)}


def test_commencement_reads_the_exceptions_after_daman():
    text = (
        "제1조(시행일) 이 법은 공포 후 6개월이 경과한 날부터 시행한다. 다만, 제13조, 제101조의 개정규정은 "
        "공포 후 8개월이 경과한 날부터 시행하고, 제44조의4의 개정규정은 2027년 1월 1일부터 시행한다."
    )
    base, exceptions = commencement(text, PROMULGATED)
    assert base == date(2026, 10, 8)
    assert exceptions == {"제13조": date(2026, 12, 8), "제101조": date(2026, 12, 8), "제44조의4": date(2027, 1, 1)}


def test_only_the_articles_an_amendment_changed_wait_for_it():
    # 최저임금법: the version of 2026.4.7 changes 제2조 only; 제1조 has been in force.
    content = _law(
        "2026-04-07",
        "2026-12-08",
        "##### 제1조 (목적)\n\n목적을 정한다.\n\n##### 제2조 (정의)\n\n정의를 정한다. <개정 2020.5.26, 2026.4.7>\n\n"
        "##### 제3조 (적용)\n\n적용한다. <개정 2020.5.26>",
        "부칙 <제17326호,2020.5.26>\n\n이 법은 공포한 날부터 시행한다.\n\n"
        "부칙 <제21534호,2026.4.7>\n\n제1조(시행일) 이 법은 공포 후 8개월이 경과한 날부터 시행한다.",
    )
    assert document_dates(content) == {"제1조": "", "제2조": "2026-12-08", "제3조": "2020-05-26"}


def test_a_changed_article_waits_even_when_the_law_is_in_force():
    # 근로기준법: in force since 2026-10-02, but 제13조 (2026.4.7) and the unnoted
    # 제44조의4 wait for the dates the 부칙 names; another law's 부칙 names its own articles.
    content = _law(
        "2026-08-04",
        "2026-10-02",
        "##### 제2조 (정의)\n\n정의. <개정 2020.5.26>\n\n##### 제13조 (보고)\n\n보고한다. <개정 2010.6.4, 2026.4.7>\n\n"
        "##### 제44조의4 (구분지급)\n\n구분하여 지급한다.\n\n##### 제54조 (휴게)\n\n휴게. <개정 2026.8.4>\n\n"
        "##### 제105조\n\n삭제 <2026.4.7>",
        "부칙 <제17326호,2020.5.26>\n\n이 법은 공포한 날부터 시행한다.\n\n"
        "부칙 <제21533호,2026.4.7>\n\n제1조(시행일) 이 법은 공포 후 6개월이 경과한 날부터 시행한다. 다만, "
        "제13조 및 제105조의 개정규정은 공포 후 8개월이 경과한 날부터 시행하고, 제44조의4의 개정규정은 "
        "2027년 1월 1일부터 시행한다.\n\n"
        "부칙(형사소송법) <제21857호,2026.8.4>\n\n제1조(시행일) 이 법은 2026년 10월 2일부터 시행한다. "
        "다만, 제2조의 개정규정은 2028년 1월 1일부터 시행한다.",
    )
    dates = document_dates(content)
    assert dates["제13조"] == "2026-12-08"
    assert dates["제105조"] == "2026-12-08"
    assert dates["제44조의4"] == "2027-01-01"
    assert dates["제54조"] == "2026-10-02"
    # 제2조 is in force; the 2028 date belongs to 형사소송법's own 제2조. The latest
    # amendment noted what it changed, so the older date stands.
    assert dates["제2조"] == "2020-05-26"


def test_without_notes_for_the_latest_amendment_articles_keep_the_law_date():
    # 산업재해보상보험법: the 부칙 of 2026.9.29 is there, but no article notes it, so
    # any article may be one it changed.
    content = _law(
        "2026-09-29",
        "2027-03-30",
        "##### 제1조 (목적)\n\n목적.\n\n##### 제2조 (정의)\n\n정의. <개정 2020.5.26>",
        "부칙 <제17326호,2020.5.26>\n\n이 법은 공포한 날부터 시행한다.\n\n"
        "부칙 <제22025호,2026.9.29>\n\n이 법은 공포 후 6개월이 경과한 날부터 시행한다.",
    )
    assert document_dates(content) == {}


def test_start_wording_variants_and_month_end():
    assert commencement_day("공포 후 1년 6개월이 경과한 날부터", date(2025, 11, 11)) == date(2027, 5, 12)
    assert commencement_day("공포일부터", PROMULGATED) == PROMULGATED
    assert commencement_day("공포한 날로부터", PROMULGATED) == PROMULGATED
    # The period runs from 5.1 (민법 제157조) and ends 10.31 (제160조); it starts 11.1.
    assert commencement_day("공포 후 6개월이 경과한 날부터", date(2026, 4, 30)) == date(2026, 11, 1)


def test_commencement_reads_short_and_listed_exceptions():
    text = "제1조(시행일) 이 영은 공포한 날부터 시행한다. 다만, 제12조는 2027년 7월 1일부터 시행한다."
    assert commencement(text, PROMULGATED)[1] == {"제12조": date(2027, 7, 1)}
    listed = (
        "제1조(시행일) 이 법은 공포 후 3개월이 경과한 날부터 시행한다. 다만, 다음 각 호의 개정규정은 "
        "해당 호에서 정한 날부터 시행한다.\n\n  1\\. 제7조의 개정규정: 2027년 7월 1일\n"
        "  2\\. 제9조 및 제10조의 개정규정: 공포 후 1년이 경과한 날\n\n제2조(적용례) 2030년 1월 1일 제3조"
    )
    base, exceptions = commencement(listed, PROMULGATED)
    assert base == date(2026, 7, 8)
    assert exceptions == {"제7조": date(2027, 7, 1), "제9조": date(2027, 4, 8), "제10조": date(2027, 4, 8)}


def test_an_older_amendment_can_start_after_a_newer_one():
    # 대기환경보전법 제2조: 2024.1.9 (공포 후 3년) starts after 2025.10.1 (공포한 날).
    content = _law(
        "2026-07-07",
        "2027-01-08",
        "##### 제2조 (정의)\n\n정의. <개정 2024.1.9, 2025.10.1>\n\n##### 제3조 (계획)\n\n계획. <개정 2026.7.7>",
        "부칙 <제19960호,2024.1.9>\n\n이 법은 공포 후 3년이 경과한 날부터 시행한다.\n\n"
        "부칙(정부조직법) <제21065호,2025.10.1>\n\n제1조(시행일) 이 법은 공포한 날부터 시행한다.\n\n"
        "부칙 <제21900호,2026.7.7>\n\n이 법은 공포 후 6개월이 경과한 날부터 시행한다.",
    )
    assert document_dates(content)["제2조"] == "2027-01-10"


def test_an_unreadable_start_keeps_the_law_date():
    # A recent 부칙 whose start cannot be read: the article keeps its law's date, and a
    # later "다만," naming it does not stand in for the missing start.
    content = _law(
        "2026-07-07",
        "2027-01-08",
        "##### 제2조 (정의)\n\n정의. <개정 2025.1.7, 2026.7.7>\n\n##### 제3조 (계획)\n\n계획. <개정 1999.1.5>",
        "부칙 <제1호,2025.1.7>\n\n이 법은 대통령령으로 정하는 날부터 시행한다.\n\n"
        "부칙 <제2호,2026.7.7>\n\n이 법은 공포 후 6개월이 경과한 날부터 시행한다. 다만, 제2조의 개정규정은 "
        "공포한 날부터 시행한다.",
    )
    dates = document_dates(content)
    assert "제2조" not in dates
    # 1999's 부칙 is missing, but it is long past: in force.
    assert dates["제3조"] == "1999-01-05"


def test_chunk_store_gives_each_article_its_date(tmp_path):
    raw = tmp_path / "raw"
    law = raw / "legalize-kr-main" / "kr" / "예시법" / "법률.md"
    law.parent.mkdir(parents=True)
    law.write_text(
        _law(
            "2026-04-07",
            "2026-12-08",
            "##### 제1조 (목적)\n\n목적을 정한다.\n\n##### 제2조 (정의)\n\n정의를 정한다. <개정 2026.4.7>",
            "부칙 <제21534호,2026.4.7>\n\n이 법은 공포 후 8개월이 경과한 날부터 시행한다.",
        ),
        encoding="utf-8",
    )
    dates_path = tmp_path / "article_dates.sqlite3"
    assert build(raw, [law], dates_path) == 2

    source_path = "legalize-kr-main/kr/예시법/법률.md"
    chunks = [
        {
            "id": article,
            "text": f"##### {article}\n이 조문의 본문은 서른 글자를 넘도록 충분히 길게 적어 둡니다.",
            "metadata": {
                "document_id": "doc",
                "document_title": "예시법",
                "authority_type": "statute",
                "source_path": source_path,
                "article_number": article,
                "effective_date": "2026-12-08",
            },
        }
        for article in ("제1조", "제2조", "제3조")
    ]
    build_chunk_store(chunks, tmp_path / "chunks.sqlite3")

    records = {r["id"]: r["metadata"] for r in ChunkStore(tmp_path / "chunks.sqlite3", dates_path).get(["제1조", "제2조", "제3조"])}
    assert records["제1조"]["effective_date"] == ""
    assert records["제1조"]["law_effective_date"] == "2026-12-08"
    assert records["제2조"]["effective_date"] == "2026-12-08"
    assert records["제3조"]["effective_date"] == "2026-12-08"  # not in the file: the law's
    assert "law_effective_date" not in records["제3조"]

    plain = ChunkStore(tmp_path / "chunks.sqlite3", tmp_path / "missing.sqlite3").get(["제1조"])
    assert plain[0]["metadata"]["effective_date"] == "2026-12-08"
