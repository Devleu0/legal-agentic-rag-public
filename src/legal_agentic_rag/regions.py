"""Whether a question is about one local government, so ordinances are worth searching.

Ordinances are 70% of the corpus but answer only questions about a particular city,
county or district. An everyday question ("보증금을 안 돌려줘요") searched against
them finds some council's rule that sounds alike, so they are searched only when the
question names a local government ("대전 대덕구에서…", "파주에서…") or asks about an
ordinance outright.

A search for such a question keeps to that government's ordinances (region_keys):
searched across the whole country, "남동구" found 울산 동구's rule that sounds alike,
and only 3 of 25 ordinance questions found their source. A district's question also
covers its metropolitan government's own ordinances (_본청), which apply there too.

regions.txt is built from ordinance titles, region_pairs.txt and rule_agencies.txt
from the raw folders, by scripts/build_regions.py.
"""

import re
from functools import lru_cache
from pathlib import Path

REGIONS_FILE = Path(__file__).with_name("regions.txt")
PAIRS_FILE = Path(__file__).with_name("region_pairs.txt")
AGENCIES_FILE = Path(__file__).with_name("rule_agencies.txt")
# Names in regions.txt and the folders the ordinances sit in now. Gwangju's and
# Jeollanam-do's newer ordinances are under the merged 전남광주통합특별시.
METROPOLITAN_FOLDERS = {
    "강원도": ("강원특별자치도",),
    "전라북도": ("전북특별자치도",),
    "광주광역시": ("광주광역시", "전남광주통합특별시"),
    "전라남도": ("전라남도", "전남광주통합특별시"),
}
EDUCATION_WORDS = re.compile(r"학교|학생|교육|교원|교사|유치원|학원")
# Questions whose answer is a local rule: support, fees, facilities, local taxes.
# Without a place named, these need one (local_topic), not a search of all 243 governments.
# Bare 수당, 출산, 전입, 감면 are left out: 주휴수당, 해고예고수당, 출산휴가 and 전입신고
# are national labor and lease questions.
LOCAL_TOPICS = re.compile(
    r"조례|우리\s?(?:동네|지역|시|군|구)|지원금|보조금|지원\s?사업|장려금|바우처|"
    r"(?:아동|양육|육아|청년|출산|돌봄)\s?수당|출산\s?(?:지원|축하|장려)|전입\s?(?:지원|장려)|"
    r"(?:세|요금|사용료|수수료)\s?감면|사용료|공공시설|주민센터|공영주차장|쓰레기|종량제"
)
# With the place set on screen, any question about a support program or what the local
# government gives counts too: "시에서 받을 수 있는 지원이 있나요?" names no 지원금
# (live test R2). Without a place these stay out, so a question is not sent to ask for one.
# Not 지원 alone: "채용에 지원했는데", "법률 지원을 받을 수 있나요" are not about a local program.
HOME_TOPICS = re.compile(
    r"지원\s?(?:금|사업|제도|정책|대상)|혜택|수당|감면|"
    r"(?<![가-힣])(?:시|구|군|도|동네)(?:청)?에서\s?(?:받|주|해\s?주|하는|지원)"
)
# The allowances of a job (근로기준법, 고용보험법), in any spelling: 연장근로수당, 주휴 수당.
WAGE_ALLOWANCE = re.compile(r"(?:주휴|예고|연장|야간|휴일|연차|휴업|실업|초과|시간\s?외|근로|직무|직책)\s?(?:근로|근무)?\s?수당")

# How people say the metropolitan governments.
METROPOLITAN_SHORT = {
    "서울특별시": "서울",
    "부산광역시": "부산",
    "대구광역시": "대구",
    "인천광역시": "인천",
    "광주광역시": "광주",
    "대전광역시": "대전",
    "울산광역시": "울산",
    "세종특별자치시": "세종",
    "경기도": "경기",
    "강원도": "강원",
    "강원특별자치도": "강원",
    "충청북도": "충북",
    "충청남도": "충남",
    "전북특별자치도": "전북",
    "전라남도": "전남",
    "경상북도": "경북",
    "경상남도": "경남",
    "제주특별자치도": "제주",
}
# Short names ("수원" for 수원시) that are also everyday words: 예산 (budget),
# 연수 (training), 동작 (movement), 상주 (chief mourner), … Their full names still count.
COMMON_WORDS = frozenset(
    "예산 연수 수영 음성 영양 사상 상주 기장 공주 고령 장수 진주 보은 영광 양산 남해 동해 서해 "
    "완주 진도 동작 청도 영동 하동 성주 인제 구리 광명 수성 의성 영주 화성 장성 고성 신안 강화 "
    "광산 오산 무안 사천 금천 영도 영천 단양 청송 함안 대덕 양주 홍성 진안 정선 중구 동구 서구 "
    "남구 북구 경기 부여 이천 유성".split()
)
# A name ends where the word ends or a particle begins: "파주에서", "서울시", "경주시의회".
# 이/가 are left out so "고양이" is not 고양시.
_END = r"(?=$|[^가-힣]|[에의은는을를도와과로시군구청민내])"
LOCAL_WORDS = re.compile(r"조례|시의회|군의회|구의회|도의회")


@lru_cache(maxsize=1)
def _patterns() -> list[tuple[str, re.Pattern[str]]]:
    names = REGIONS_FILE.read_text(encoding="utf-8").split() if REGIONS_FILE.is_file() else []
    patterns: list[tuple[str, re.Pattern[str]]] = []
    for name in names:
        forms = {name}
        short = METROPOLITAN_SHORT.get(name) or (name[:-1] if name[-1] in "시군구" else None)
        if short and len(short) >= 2 and short not in COMMON_WORDS:
            forms.add(short)
        # Short forms and two-syllable names ("동구") must also start a word.
        alternatives = "|".join(
            re.escape(form) if len(form) >= 3 and form == name else r"(?<![가-힣])" + re.escape(form)
            for form in sorted(forms, key=len, reverse=True)
        )
        patterns.append((name, re.compile(f"(?:{alternatives}){_END}")))
    return patterns


def mentioned_regions(question: str) -> list[str]:
    """Local governments the question names, by their full names."""
    return [name for name, pattern in _patterns() if pattern.search(question)]


def asks_local(question: str) -> bool:
    return bool(LOCAL_WORDS.search(question)) or bool(mentioned_regions(question))


def support_question(question: str) -> bool:
    """A question about what a government gives (지원금, 혜택, 수당, 감면), not a wage allowance."""
    return bool(HOME_TOPICS.search(question)) and not WAGE_ALLOWANCE.search(question)


def local_topic(question: str, home: bool = False) -> bool:
    """A question a local rule answers, whether or not it names the place. With home (a
    place set on screen), also any question about a support program; a general legal
    question (dismissal, a deposit withheld) is still not one."""
    if LOCAL_TOPICS.search(question):
        return True
    from legal_agentic_rag.case import detect_issue

    return (
        home
        and bool(HOME_TOPICS.search(question))
        and not WAGE_ALLOWANCE.search(question)
        and detect_issue(question) is None
    )


@lru_cache(maxsize=1)
def _pairs() -> dict[str, tuple[str, ...]]:
    """Folder name of a government ("동구", "_본청") -> metropolitan folders it is under."""
    found: dict[str, list[str]] = {}
    lines = PAIRS_FILE.read_text(encoding="utf-8").splitlines() if PAIRS_FILE.is_file() else []
    for line in lines:
        metro, _, local = line.partition(" ")
        if local:
            found.setdefault(local, []).append(metro)
            found.setdefault(metro, [])
    return {name: tuple(metros) for name, metros in found.items()}


def _metro_folders(name: str) -> tuple[str, ...]:
    pairs = _pairs()
    return tuple(f for f in METROPOLITAN_FOLDERS.get(name, (name,)) if f in pairs and not pairs[f])


def region_keys(question: str, home: str | None = None) -> list[str]:
    """The ordinance folders ("대구광역시/동구", "대구광역시/_본청") a question is about:
    the governments it names, else those of home (the place the person set on screen)
    when the question is a local one. [] when no place resolves: search everywhere.

    A district named without its city ("동구") may be any of them; naming the city too
    ("대구 동구") keeps the one."""
    names = mentioned_regions(question)
    if not names and home and (asks_local(question) or local_topic(question, home=True)):
        names = mentioned_regions(home)
    pairs = _pairs()
    # "광주" is both 광주광역시 and 경기도 광주시: 광주시 when written so ("광주시") or with its
    # province ("경기 광주", "경기도 광주"), unless the city's full name or one of its
    # districts ("광주 북구") is there.
    for metro, short in METROPOLITAN_SHORT.items():
        local = short + "시"
        if metro in names and local in names:
            districts = [
                n for n in names if n not in (metro, local) and set(_metro_folders(metro)) & set(pairs.get(n, ()))
            ]
            province = any(m in question or METROPOLITAN_SHORT.get(m, m) in question for m in pairs.get(local, ()))
            keep_local = (local in question or province) and not (metro in question or districts)
            names.remove(metro if keep_local else local)
    metros = {folder for name in names for folder in _metro_folders(name)}
    keys: list[str] = []
    covered: set[str] = set()
    for name in names:
        candidates = [m for m in pairs.get(name, ()) if not name.startswith("_")]
        if not candidates:
            continue
        chosen = [m for m in candidates if m in metros] or candidates
        covered.update(chosen)
        keys += [f"{m}/{name}" for m in chosen] + [f"{m}/_본청" for m in chosen]
    for metro in sorted(metros):
        if metro not in covered:
            keys.append(f"{metro}/_본청")
    if EDUCATION_WORDS.search(question):
        keys += [f"{key.split('/')[0]}/_교육청" for key in keys]
    return [key for key in dict.fromkeys(keys) if key.split("/")[1] in pairs]


# Title words that say nothing of a subject, and the governments ordinance titles open with.
GENERIC_TITLE_WORDS = frozenset(
    "조례 규칙 관한 및 운영 지원 설치 관리 등 위원회 구성 기본 육성 시행 사업 시설 대한 따른 위한 "
    "활성화 진흥 보호 촉진 조성 증진 주민 시민 군민 구민 도민".split()
)
_PLACE_WORD = re.compile(r"(?:특별시|광역시|특별자치시|특별자치도|통합특별시|도|시|군|구)$")
# A particle on a title word ("지원에 관한") is not part of its subject.
_PARTICLE = re.compile(r"(?:에|의|을|를|과|와|으로|로)$")


@lru_cache(maxsize=256)
def _question_core(question: str) -> str:
    """The question without spaces and without the places it names, so "대덕구의회 …" or
    "광주·대구 …" titles do not match on the place alone. Read once per question, not per title."""
    compact = re.sub(r"\s+", "", question)
    for name in mentioned_regions(question):
        for form in (name, METROPOLITAN_SHORT.get(name, ""), name[:-1] if name[-1] in "시군구" else ""):
            if len(form) >= 2:
                compact = compact.replace(form, " ")
    return compact


# Generic words inside a word written without spaces: "운영및지원조례" says nothing either.
# Single letters (및, 등) stay: taken out of "평등", "고등학교" they would break real words.
_GENERIC_INSIDE = re.compile("|".join(sorted((w for w in GENERIC_TITLE_WORDS if len(w) > 1), key=len, reverse=True)))


def subject_match(question: str, title: str) -> int:
    """How much of the question's subject an ordinance title names, in letters: a title
    word found whole in the question counts twice its length, one found by three of its
    letters ("체육시설" in "체육 시설에서" by "체육시") counts 3, so "놀이터" outweighs a piece
    like "이용시" taken across "이용 시간". Place names, particles and generic words such as
    조례·운영·지원 count nothing, also inside a word ("…지원조례")."""
    compact = _question_core(question)
    score = 0
    for word in re.split(r"[\s·ㆍ(),]+", title):
        if len(word) > 2:
            word = _PARTICLE.sub("", word)
        if len(word) < 2 or _PLACE_WORD.search(word):
            continue
        parts = [part for part in _GENERIC_INSIDE.sub(" ", word).split() if len(part) >= 2]
        whole = [part for part in parts if part in compact]
        # Pieces of the whole word, so "급식지" still ties "아동급식지원" to "급식 지원", but
        # none that holds a generic word ("지원조" of "…지원조례").
        pieces = (word[i : i + 3] for i in range(len(word) - 2))
        if whole:
            score += 2 * sum(len(part) for part in whole)
        elif parts and any(p in compact and not _GENERIC_INSIDE.search(p) for p in pieces):
            score += 3
    return score


def region_of(source_path: str) -> str | None:
    """"대구광역시/동구" for an ordinance under ordinance-kr-main/대구광역시/동구/…."""
    parts = source_path.split("/")
    if len(parts) < 4 or parts[0] != "ordinance-kr-main":
        return None
    return f"{parts[1]}/{parts[2]}"


@lru_cache(maxsize=1)
def _agencies() -> tuple[str, ...]:
    names = AGENCIES_FILE.read_text(encoding="utf-8").split() if AGENCIES_FILE.is_file() else []
    # Longest first, so "고용노동부고객상담센터" is not also read as "고용노동부".
    return tuple(sorted((n for n in names if len(n) >= 3), key=len, reverse=True))


def named_agencies(question: str) -> list[str]:
    """Ministries and agencies that issue administrative rules, named in the question."""
    found: list[str] = []
    rest = question
    for name in _agencies():
        if name in rest:
            found.append(name)
            rest = rest.replace(name, " ")
    return found


_OFFICE_FIELD = re.compile(r"^(지자체기관명|담당부서):\s*'?([^'\n]*)'?\s*$", re.MULTILINE)


def ordinance_office(raw_root: Path, source_path: str) -> dict[str, str] | None:
    """{"government": "경기도 수원시", "department": "관광축제팀"} from an ordinance's
    front matter, so the person knows whom to ask about applying. The chunk store does
    not keep these fields, so the raw file's head is read; None when it is not there."""
    if region_of(source_path) is None:
        return None
    try:
        with (raw_root / source_path).open(encoding="utf-8") as source:
            head = source.read(2000)
    except OSError:
        return None
    fields = dict(_OFFICE_FIELD.findall(head.split("\n---", 1)[0]))
    office = {"government": fields.get("지자체기관명", ""), "department": fields.get("담당부서", "")}
    return office if any(office.values()) else None


_METRO_NAME = re.compile(r"[가-힣]{1,4}(?:특별자치시|특별자치도|통합특별시|특별시|광역시)")


def fix_place_typos(text: str, context: list[str]) -> str:
    """A city or province name in an answer that exists nowhere and is one letter off a
    name in the context (the question, the sources) is replaced by that name: the model
    once wrote "강주광역시" for 광주광역시 (live test R7). Names that exist are left alone,
    as is anything without a near match in the context."""
    known = set(METROPOLITAN_SHORT) | {name for name, metros in _pairs().items() if not metros}
    seen = {name for part in context for name in _METRO_NAME.findall(part) if name in known}

    def fix(match: re.Match[str]) -> str:
        word = match.group(0)
        if word in known:
            return word
        near = [n for n in seen if len(n) == len(word) and sum(a != b for a, b in zip(n, word)) == 1]
        return near[0] if len(near) == 1 else word

    return _METRO_NAME.sub(fix, text)


def agency_of(source_path: str) -> tuple[str, ...]:
    """The ministry and agency folders of an administrative rule (admrule-kr-main/{부}/{기관}/…)."""
    parts = source_path.split("/")
    if len(parts) < 3 or parts[0] != "admrule-kr-main":
        return ()
    return tuple(part for part in parts[1:3] if not part.startswith("_"))
