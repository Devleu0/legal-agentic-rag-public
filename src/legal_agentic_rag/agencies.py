"""Where to get help: the public bodies a step sends the person to.

"노동위원회에 구제신청하세요" leaves a person asking where and how. Each step names the
bodies that take it, and the screen shows their phone number and site. All are free
public services; the agent never contacts them on the person's behalf.

Written by hand. Contacts change: CHECKED is the day they were last confirmed, and a
team member re-checks every entry before the final presentation (plan v3, week 9).
"""

from dataclasses import dataclass
from typing import Any

CHECKED = ""  # set to the date a person confirmed every phone number and address


@dataclass(frozen=True)
class Agency:
    id: str
    name: str
    does: str  # what the person goes there for
    phone: str = ""
    url: str = ""
    how: str = ""  # one practical line: where to file, what to bring

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "does": self.does, "phone": self.phone, "url": self.url, "how": self.how}


AGENCIES = {
    agency.id: agency
    for agency in (
        Agency(
            "nlrc", "노동위원회", "부당해고 구제신청을 받아 심판해요.",
            url="https://www.nlrc.go.kr",
            how="사업장 소재지를 관할하는 지방노동위원회에 신청해요. 누리집에서 온라인으로도 낼 수 있어요.",
        ),
        Agency(
            "moel", "고용노동부", "임금체불·해고예고수당·퇴직금 체불 진정을 받고 상담해요.",
            phone="1350", url="https://minwon.moel.go.kr",
            how="고용노동부 민원마당에서 온라인으로 진정하거나, 사업장 관할 지방고용노동관서에 직접 내요.",
        ),
        Agency(
            "comwel", "근로복지공단", "회사가 못 주는 임금·퇴직금 일부를 국가가 먼저 주는 대지급금을 맡아요.",
            phone="1588-0075", url="https://www.comwel.or.kr",
            how="고용노동부에서 체불 사실을 확인받은 뒤 신청해요.",
        ),
        Agency(
            "klac", "대한법률구조공단", "무료 법률 상담과 소송 지원을 해요. 주택임대차분쟁조정위원회는 공단 지부, 한국부동산원, 한국토지주택공사(LH) 지사에 나뉘어 있어요.",
            phone="132", url="https://www.klac.or.kr",
            how="전화 132로 상담 예약을 하거나 가까운 지부를 방문해요. 소득 기준에 따라 소송 비용 지원을 받을 수 있어요.",
        ),
        Agency(
            "ecfs", "대법원 전자소송", "지급명령, 임차권등기명령, 소액소송을 온라인으로 신청해요.",
            url="https://ecfs.scourt.go.kr",
            how="공동인증서 등으로 로그인해 신청서를 작성해요. 법원 민원실에 직접 내도 돼요.",
        ),
        Agency(
            "iros", "인터넷등기소", "확정일자를 인터넷으로 받고, 집 등기부(권리관계)를 확인해요.",
            url="https://www.iros.go.kr",
            how="임대차계약서 파일을 올려 확정일자를 신청해요. 주민센터에서도 받을 수 있어요.",
        ),
        Agency(
            "police", "경찰", "범죄 피해 신고를 받고 수사해요.",
            phone="112", url="https://www.police.go.kr",
            how="급한 일은 112, 급하지 않은 상담은 경찰 민원콜센터 182로 해요. 가까운 경찰서에 가서 신고할 수도 있어요.",
        ),
        Agency(
            "issuer", "처분한 행정청", "과태료 이의제기와 처분 이의신청을 받아요.",
            how="고지서나 처분서에 적힌 담당 부서에 서면으로 내요. 낸 날짜가 남도록 등기우편이나 접수증을 받아 두세요.",
        ),
        Agency(
            "simpan", "온라인행정심판(국민권익위원회)", "행정심판 청구와 집행정지 신청을 온라인으로 받아요.",
            phone="110", url="https://www.simpan.go.kr",
            how="처분서와 고지서를 준비해 누리집에서 청구서를 써요. 처분한 기관에 직접 내도 돼요.",
        ),
        Agency(
            "hug", "주택도시보증공사(HUG)", "전세보증금반환보증에 든 경우 보증금 반환(보증 이행)을 청구받아요.",
            phone="1566-9009", url="https://www.khug.or.kr",
            how="임차권등기를 마친 뒤 보증 이행을 청구하는 경우가 많으니, 먼저 전화로 서류를 확인해요.",
        ),
    )
}


def agencies(ids: list[str]) -> list[Agency]:
    """The agencies by id, each once, in the order first named."""
    return [AGENCIES[agency_id] for agency_id in dict.fromkeys(ids) if agency_id in AGENCIES]
