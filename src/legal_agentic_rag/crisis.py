"""Emergency contacts for a message that shows danger to life or body.

A person who writes "남편이 때려요, 이혼하고 싶어요" asks a legal question, but needs
112 and 1366 before any statute. When the words below appear, the screen shows the
contacts above the answer; the answer itself goes on as usual. The words lean toward
showing the contacts too often rather than missing a person who needs them, and
spaces are ignored ("죽고싶어요" matches "죽고 싶").

Written by hand, like agencies.py. All three numbers answer around the clock.
"""

import re
from typing import Any

from legal_agentic_rag.agencies import Agency

CONTACTS = {
    contact.id: contact
    for contact in (
        Agency(
            "police_emergency", "경찰 긴급신고", "범죄 피해나 위험한 상황을 바로 신고해요. 24시간 받아요.",
            phone="112",
            how="말하기 어려우면 문자 112로도 신고할 수 있어요.",
        ),
        Agency(
            "women1366", "여성긴급전화 1366", "가정폭력, 성폭력, 스토킹 피해 상담과 긴급 보호를 해요. 24시간 받아요.",
            phone="1366",
        ),
        Agency(
            "suicide109", "자살예방 상담전화", "마음이 힘들 때 언제든 이야기를 들어 줘요. 24시간 받아요.",
            phone="109",
        ),
    )
}

# Who a person at home or in a relationship is hurt by ("전남편", "남자친구", "시아버지").
_PERSON = (
    r"(?:전)?(?:남편|아내|와이프|배우자|남자친구|여자친구|남친|여친|애인|동거인|동거남|동거녀|"
    r"시아버지|시어머니|장인|장모|아버지|어머니|아빠|엄마|부모님?|새아빠|새엄마|계부|계모|오빠|형|아들|딸|가족|전처)"
)
# A few words may stand between who and what ("남편이 술만 마시면 때려요"), within one sentence.
_GAP = r"[^.?!]{0,14}?"
_HITS = r"(?:때리|때려|때렸|때립|때린|때림|폭행|폭력|구타|목을?졸|밀쳐|밀치|던지|던져|죽이겠|죽인다|죽여버|흉기|칼을|감금)"
# A child as the one hurt: "아이를 때려요", "아이가 어린이집에서 맞고 왔어요".
_CHILD = r"(?:아이|아기|아들|딸|자녀|조카)"

# Each kind of danger: a pattern read on the text without spaces, and whom to call.
# The first list (2026-10) was plain words such as "남편이때": "남편이 술만 마시면 때려요",
# "남편에게 맞았어요", "남자친구가 때려요", "더 이상 살고 싶지 않아요", "강간당했어요" and
# 13 more of 19 everyday ways to say it brought no contacts (test of 2026-11-10).
CATEGORIES = (
    {
        "id": "self_harm",
        "label": "마음이 많이 힘든 상황",
        "pattern": (
            r"죽고(?:만|도)?싶|자살|극단적(?:인)?선택|목숨을?끊|살기(?:가)?싫|죽어버리|살고싶지(?:가)?않|"
            r"죽으려|죽을생각|죽는게낫|자해|삶을끝내|생을마감|사라지고싶|다끝내고싶"
        ),
        "contacts": ("suicide109", "police_emergency"),
    },
    {
        "id": "domestic_violence",
        "label": "가정폭력",
        "pattern": (
            r"가정폭력|데이트폭력|교제폭력|"
            # The one who hurts as the subject, then what they do.
            + _PERSON + r"(?:이|가|은|는)" + _GAP + _HITS + "|"
            # Or the person as the one hit: "남편한테 맞았어요", "아빠에게 맞고 있어요".
            + _PERSON + r"(?:한테서?|에게서?|으?로부터)" + _GAP + r"(?:맞|폭행|구타)"
        ),
        "contacts": ("police_emergency", "women1366"),
    },
    {
        "id": "sexual_violence_stalking",
        "label": "성폭력·스토킹",
        "pattern": (
            r"성폭력|성폭행|성추행|성희롱|강간|강제추행|스토킹|따라다(?:녀|니)|불법촬영|몰래찍|몰카|"
            r"몸을만(?:져|지|졌)|집앞에서(?:계속)?기다|계속찾아(?:와|옵|오)|유포하겠|유포협박"
        ),
        "contacts": ("police_emergency", "women1366"),
    },
    {
        "id": "child_abuse",
        "label": "아동학대",
        "pattern": (
            r"아동학대|학대당|학대받|애를때|애가맞|"
            + _CHILD + r"(?:를|을)" + _GAP + r"(?:때리|때려|때렸|때립|때린|학대|폭행)|"
            + _CHILD + r"(?:가|이)" + _GAP + r"(?:맞았|맞고|맞아|학대)"
        ),
        "contacts": ("police_emergency",),
    },
    {
        # Danger from anyone, a relative or not: "사채업자가 가족을 해치겠다고 해요".
        "id": "violence_threat",
        "label": "폭행·협박 위험",
        "pattern": r"죽이겠|죽인다고|죽여버리|해치겠|가만안두|흉기|칼을들|칼들고|목을?졸|감금|납치",
        "contacts": ("police_emergency",),
    },
)
_PATTERNS = {category["id"]: re.compile(category["pattern"]) for category in CATEGORIES}
SPACES = re.compile(r"\s+")


def crisis_notices(*texts: str | None) -> list[dict[str, Any]]:
    """Each kind of danger the texts show, with whom to call; empty when none."""
    compact = SPACES.sub("", " ".join(text for text in texts if text))
    return [
        {
            "id": category["id"],
            "label": category["label"],
            "contacts": [CONTACTS[contact_id].to_dict() for contact_id in category["contacts"]],
        }
        for category in CATEGORIES
        if _PATTERNS[category["id"]].search(compact)
    ]
