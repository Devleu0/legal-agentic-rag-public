"""What the service does not handle, said up front.

The agent sees a case through only for 전월세 (deposit, renewal), 임금·해고
(dismissal, unpaid wages, severance), money lent and 과태료·행정처분. Any other question is answered from the sources
when they hold up, or withheld; either way the person is told where the service stops
and where to go instead. Criminal matters (punishment, complaints to the police) are
named apart, because a person asking "감옥 보낼 수 있나요?" needs the police, not a
statute summary (plan v3, demo 3).

A shop or office lease is named apart too. Its deposit and renewal look like the 전월세
issues, but 상가건물 임대차보호법 applies, not 주택임대차보호법, with other periods
and conditions (renewal up to ten years in all), so the 전월세 case would give wrong
guidance (ROADMAP R1).

A question a local rule answers (support, fees, local facilities) is told which
government's ordinances were searched, or asked to name one: searched across the
country it finds some other council's rule that sounds alike. Amounts and periods of
support are often set each year by notice rather than in the ordinance, so it is told
to check with the department in charge.
"""

import re
from typing import Any

from legal_agentic_rag.agencies import agencies
from legal_agentic_rag.regions import local_topic, mentioned_regions, region_keys

CRIMINAL = re.compile(r"감옥|교도소|징역|고소|처벌|경찰|형사|폭행|사기|절도|뺑소니|도망|협박|스토킹|성범죄")
# Asking what help a victim gets is not a criminal matter: "전세사기 피해자로 인정받으면 어떤
# 지원을 받나요?" was told that 형사 사건 is not what the service handles and sent to the
# police (test of 2026-11-12). It is one again when the person wants punishment.
VICTIM_SUPPORT = re.compile(
    r"피해자\s?(?:로\s?)?(?:인정|결정|지원|등록)|피해\s?지원|지원\s?(?:받|금|대상|제도|사업|을|이)|특별법|"
    r"긴급\s?주거|저리\s?대출|경매\s?유예"
)
PUNISHMENT = re.compile(r"감옥|교도소|징역|고소|처벌|경찰|형사|신고")
# A realtor's office (부동산 사무실) and a building's management office (관리사무실) are
# where homes are let and run too, so they do not count; nor does 상가주택 (a home above shops).
COMMERCIAL = re.compile(r"상가(?!\s?주택)|가게|점포|(?<!부동산 )(?<!부동산)(?<!관리)사무실|매장|권리금|사업자\s*등록")
# A dwelling named outright: "1층이 가게인 빌라", "상가주택 2층 원룸" are homes, and
# 주택임대차보호법 covers a home in a building that is partly a shop (제2조). Not 집주인,
# 주택 or 아파트: people call a shop's landlord 집주인, and "아파트 상가" is a shop.
HOME = re.compile(r"원룸|투룸|빌라|다세대|다가구|(?:우리|사는)\s?집|전입\s?신고|거주")
# Renting the shop itself: "상가주택 1층 가게를 임차했는데" is a shop lease even in a home building.
BUSINESS = re.compile(r"장사|영업|권리금|사업자|운영하|(?:가게|점포|매장|사무실)[을를]\s?(?:임차|빌|얻|계약)")
# A business named by its trade. People rarely write 상가: "카페를 5년째 운영 중인데 건물주가
# 재계약을 안 해준대요", "미용실 보증금을 안 돌려줘요" and "식당 임대차 계약 갱신" were all
# taken into the home-lease case, whose renewal is one request for two years where a
# shop's runs to ten (test of 2026-11-10).
TRADE = re.compile(
    r"카페|커피숍|식당|음식점|미용실|네일\s?샵|편의점|학원|치킨집|술집|주점|호프집|빵집|분식집|고깃집|"
    r"PC방|피시방|노래방|세탁소|헬스장|공방|꽃집|상점|공장"
)
# The trade is the person's own place of business (they run it, or rent its premises) ...
RUNS = re.compile(
    r"운영|장사|영업|개업|창업|차렸|차린|인수|권리금|사업자|건물주|임대|임차|세입|재계약|갱신|월세|보증금|나가라|비워"
)
# ... and not where they work or buy: "식당에서 2년 일했는데 그만 나오래요", "헬스장 환불".
WORKS_THERE = re.compile(r"알바|아르바이트|일하|일했|일한|근무|직원|해고|월급|임금|급여|퇴직금|환불|회원권")
LEASE = re.compile(r"보증금|월세|임대|임차|세입|갱신|재계약|계약|건물주|집주인|권리금|나가라|비워")


def commercial_place(message: str) -> bool:
    """The message names a shop, office or business, and no dwelling unless the shop is
    what is rented: a lease about it is not a home's."""
    named = bool(COMMERCIAL.search(message)) or (
        bool(TRADE.search(message)) and bool(RUNS.search(message)) and not WORKS_THERE.search(message)
    )
    return named and (bool(BUSINESS.search(message)) or not HOME.search(message))


def commercial_lease(message: str) -> bool:
    """The message is about leasing a shop or office."""
    return commercial_place(message) and bool(LEASE.search(message))


def _places(keys: list[str]) -> str:
    """"대구광역시 동구, 대구광역시" for the folders searched. The merged 전남광주통합특별시
    folder is searched along with 광주광역시 and 전라남도 but not named beside them."""
    shown = [key for key in keys if not key.startswith("전남광주통합특별시/")] or keys
    return ", ".join(dict.fromkeys(key.replace("/_본청", "").replace("/_교육청", " 교육청").replace("/", " ") for key in shown))


def scope_notice(message: str, home: str | None = None) -> dict[str, Any]:
    """A notice for a question outside the cases the agent handles. home is the place
    the person set on screen ("광주광역시 북구")."""
    if CRIMINAL.search(message) and not (VICTIM_SUPPORT.search(message) and not PUNISHMENT.search(message)):
        return {
            "area": "criminal",
            "text": "형사 사건(처벌, 고소)은 이 서비스가 끝까지 돕는 분야가 아니에요. 찾은 근거로 일반 안내만 하거나, "
            "근거가 부족하면 그렇다고 함께 알려 드려요. 피해를 신고하거나 처벌을 원하면 경찰에, 법률 상담은 대한법률구조공단에 문의하세요.",
            "agencies": [a.to_dict() for a in agencies(["police", "klac"])],
        }
    if commercial_lease(message):
        return {
            "area": "commercial_lease",
            "text": "가게·사무실 같은 상가 임대차에는 주택임대차보호법이 아니라 상가건물 임대차보호법이 적용되고, 기간과 요건이 "
            "달라요(예: 계약갱신 요구는 처음 계약부터 모두 10년까지). 이 서비스는 상가 사건을 끝까지 돕지 않아요. 찾은 근거로 "
            "일반 안내만 하고, 근거가 부족하면 그렇다고 함께 알려 드려요. 상담과 상가건물임대차분쟁조정위원회 조정은 대한법률구조공단에 문의하세요.",
            "agencies": [a.to_dict() for a in agencies(["klac"])],
        }
    # A place in the question counts like one set on screen: "광주에 사는 세입자인데 … 보증료를
    # 지원받으려면" is told it was searched in 광주광역시's ordinances.
    if local_topic(message, home=bool(home) or bool(mentioned_regions(message))):
        keys = region_keys(message, home)
        return {
            "area": "local",
            "regions": keys,
            "text": (
                f"{_places(keys)}의 조례에서 찾았어요. 지원 대상과 금액, 신청 기간은 조례가 정한 범위에서 해마다 공고로 "
                "정하는 경우가 많아요. 신청 전에 근거 자료에 적힌 담당 부서나 주민센터에 확인하세요."
                if keys
                else "지역마다 조례가 달라요. 어느 시·군·구 이야기인지 질문에 적거나, 화면에서 사는 곳을 정해 두면 그 지역 조례에서 찾아요."
            ),
            "agencies": [a.to_dict() for a in agencies(["klac"])],
        }
    return {
        "area": "other",
        "text": "이 서비스는 전월세(보증금, 계약 갱신), 임금·해고(해고, 임금 체불, 퇴직금), 빌려준 돈, 과태료·행정처분 사건을 끝까지 도와요. "
        "다른 분야는 찾은 근거로 일반 안내만 하고, 근거가 부족하면 그렇다고 함께 알려 드려요. 자세한 상담은 대한법률구조공단에 문의하세요.",
        "agencies": [a.to_dict() for a in agencies(["klac"])],
    }
