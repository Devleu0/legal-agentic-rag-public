import pytest

from legal_agentic_rag import forms
from legal_agentic_rag.case import ISSUES
from legal_agentic_rag.documents import make_documents


def test_every_template_drafts_with_an_empty_form():
    for template in forms.TEMPLATES:
        document = forms.draft(template.id, {}, today="2026-11-07")
        assert document.body and document.blanks, template.id


def test_every_draft_offered_with_an_answer_can_also_be_made_from_the_form():
    offered = {document.id for issue in ISSUES for document in make_documents(issue.id, {}, "2026-11-07")}
    drafted = {forms.draft(template.id, {}, "2026-11-07").id for template in forms.TEMPLATES}
    assert offered <= drafted


def test_the_complaint_takes_the_persons_own_words_and_leaves_names_blank():
    document = forms.draft(
        "criminal_complaint",
        {"crime_kind": "사기", "incident_date": "2026-10-01", "incident_place": "중고거래 앱",
         "damage_amount": "350,000", "story": "노트북을 판다고 해 35만원을 보냈는데 물건을 보내지 않았습니다."},
        today="2026-11-07",
    )
    assert "사기 혐의로 고소" in document.body
    assert "2026년 10월 1일 중고거래 앱에서" in document.body
    assert "노트북을 판다고 해 35만원을 보냈는데" in document.body
    assert "350,000원의 피해" in document.body
    assert "[이름]" in document.blanks and "[제출할 때 직접 적기]" in document.blanks
    assert any("형사소송법 제230조" in line for line in document.how_to_send)


def test_a_complaint_for_another_crime_leaves_the_charge_blank():
    document = forms.draft("criminal_complaint", {"crime_kind": "그 밖의 범죄"}, today="2026-11-07")
    assert "[죄명, 예: 사기] 혐의" in document.body


@pytest.mark.parametrize(
    "template, values",
    [
        ("deposit_letter", {"contract_end": "2026/10/01"}),
        ("deposit_letter", {"deposit": "1억"}),
        ("remedy_application", {"workplace_size": "100명"}),
        ("criminal_complaint", {"story": "가" * (forms.MAX_TEXT + 1)}),
    ],
)
def test_a_value_not_of_its_kind_is_refused(template, values):
    with pytest.raises(ValueError):
        forms.draft(template, values, today="2026-11-07")


def test_fields_the_form_does_not_ask_for_are_ignored():
    document = forms.draft("fine_objection", {"deposit": "100", "notice_date": ""}, today="2026-11-07")
    assert "[통지 받은 날]" in document.body
