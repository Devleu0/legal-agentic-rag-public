"""Personal numbers hidden from questions that leave the server (evaluation exports).

Resident registration numbers, phone numbers, account numbers and e-mail addresses
are replaced by a label. Dates and amounts stay: an evaluation question about a
dismissal on 2026-10-16 needs that date. Digit runs are bounded by lookarounds, not
\\b, because Hangul counts as a word character ("010-1234-5678로" has no \\b after 8).
"""

import re

RESIDENT_NUMBER = re.compile(r"(?<!\d)\d{6}\s*-?\s*[1-8]\d{6}(?!\d)")
# Hyphens, dots or spaces between the groups, or none: "010.1234.5678", "02)123-4567"
# and "0212345678" went out as they were (2026-11-10).
MOBILE = re.compile(r"(?<!\d)01[016789]\s*[-.]?\s*\d{3,4}\s*[-.]?\s*\d{4}(?!\d)")
LANDLINE = re.compile(r"(?<!\d)0\d{1,2}\s*[-.)]\s*\d{3,4}\s*[-.]\s*\d{4}(?!\d)|(?<![\d.,])0[2-6]\d{7,9}(?![\d.,])")
# Digits alone are an account only when the words say so; "1200000000원" is an amount.
NAMED_ACCOUNT = re.compile(r"(계좌(?:\s?번호)?\s*[:：]?\s*)\d{10,16}(?!\d)")
CARD = re.compile(r"(?<!\d)\d{4}[ -]\d{4}[ -]\d{4}[ -]\d{4}(?!\d)")
# Banks write accounts as 3-4 hyphenated groups of 10 to 14 digits; a date has 8.
ACCOUNT = re.compile(r"(?<![\d-])\d{2,6}(?:-\d{2,8}){2,3}(?![\d-])")
ACCOUNT_DIGITS = range(10, 17)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def _account(match: re.Match[str]) -> str:
    digits = sum(char.isdigit() for char in match.group())
    return "[계좌번호]" if digits in ACCOUNT_DIGITS else match.group()


def mask(text: str) -> str:
    text = RESIDENT_NUMBER.sub("[주민등록번호]", text)
    text = MOBILE.sub("[전화번호]", text)
    text = LANDLINE.sub("[전화번호]", text)
    text = CARD.sub("[카드번호]", text)
    text = NAMED_ACCOUNT.sub(r"\1[계좌번호]", text)
    text = ACCOUNT.sub(_account, text)
    return EMAIL.sub("[이메일]", text)
