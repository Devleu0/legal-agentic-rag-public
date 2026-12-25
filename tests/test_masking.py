from legal_agentic_rag.masking import mask


def test_personal_numbers_are_hidden_even_next_to_hangul():
    text = "제 번호 010-1234-5678로 연락, 주민번호 900101-1234567, 계좌 110-123-456789, a.b@example.com"
    assert mask(text) == "제 번호 [전화번호]로 연락, 주민번호 [주민등록번호], 계좌 [계좌번호], [이메일]"
    assert mask("집 02-123-4567, 01012345678") == "집 [전화번호], [전화번호]"


def test_dates_and_amounts_stay():
    text = "2026-10-16에 해고, 보증금 200,000,000원, 2026.10.16"
    assert mask(text) == text
