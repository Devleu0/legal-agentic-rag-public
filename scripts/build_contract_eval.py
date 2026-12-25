"""Build the contract check's eval set from official answers (data/eval/contract_official_v1.jsonl).

Each case is a lease contract holding one special term (특약) that a 대한법률구조공단
(Korea Legal Aid Corporation) consultation answers on: whether it binds the tenant, or
what follows from it. The answer is copied unchanged from the KLAC Q&A files on
data.go.kr (the same files as data/eval/klac, 공공누리 제4유형), and the finding the
check should give is read from that answer:

- the answer says the term does not bind the tenant, is limited, or harms the tenant
  -> the rule of contract.py it falls under is expected;
- the answer says the term is valid and is not one of the rules' kinds -> no finding.

Where the question quotes the term, the clause is the quoted words ("quoted"); where
it only describes it, the clause states what the question describes ("described").
Questions whose answer turns on facts the contract does not show (a redevelopment
term valid only after 관리처분계획 인가, row 1219) are left out.

Needs data/eval/klac/raw/klac_qa_1.csv and klac_qa_2.csv (CP949), as downloaded by
docs/evaluation/klac.md. No model is called.

    python scripts\\build_contract_eval.py
"""

import csv
import json
from pathlib import Path

RAW = Path("data/eval/klac/raw")
OUT = Path("data/eval/contract_official_v1.jsonl")
SOURCES = {
    "klac_qa_1.csv": "https://www.data.go.kr/data/15130744/fileData.do",
    "klac_qa_2.csv": "https://www.data.go.kr/data/15130747/fileData.do",
}
LICENSE = "공공누리 제4유형(출처표시, 상업적 이용금지, 변경금지) · 대한법률구조공단"

BODY = """주택임대차계약서

임대인과 임차인은 아래 표시 주택에 관하여 다음과 같이 임대차계약을 체결한다.

제1조 (보증금과 차임) 보증금은 금 {deposit}원으로 하고, 계약금은 금 {down}원으로 계약 시에 지불하며, 잔금은 입주일에 지불한다. 차임은 매월 {rent}원으로 매월 25일에 지불한다.
제2조 (임대차기간) 임대인은 임차주택을 2027년 1월 10일까지 임차인에게 인도하며, 임대차기간은 인도일로부터 {term}로 한다.
제3조 (임차주택의 사용) 임차인은 임대인의 동의 없이 주택의 구조를 바꾸거나 전대하지 못한다.
제4조 (계약의 해제) 임차인이 잔금을 지급하기 전까지 임대인은 계약금의 배액을 상환하고, 임차인은 계약금을 포기하고 이 계약을 해제할 수 있다.
"""

# (id, file, question starts with, clause, how the clause was made, expected findings, contract values)
CASES = [
    (
        "KC-01", "klac_qa_1.csv", "임대차 계약 당시 계약서에 특약으로 임대인의 수선의무를 면제한다고",
        "1. 임대인의 수선의무는 면제하며, 임차주택의 수선은 임차인이 부담한다.", "described",
        [{"rule": "all_repairs_tenant", "contains": "수선의무는 면제"}], {},
    ),
    (
        "KC-02", "klac_qa_1.csv", "저는 해외유학이 1년 이후에 예정되어 있기 때문에",
        "", "described",
        [{"rule": "short_term", "contains": "인도일로부터 1년"}], {"term": "1년"},
    ),
    (
        "KC-03", "klac_qa_1.csv", "저는 임대인의 요구에 따라 얼마 전 보증금을 증액하여 지급하였습니다.",
        "1. 임대인은 계약기간 중 언제든지 보증금의 증액을 요구할 수 있다.", "described",
        [{"rule": "rent_increase", "contains": "언제든지 보증금의 증액"}], {},
    ),
    (
        "KC-04", "klac_qa_1.csv", "저는 임대인의 요구에 따라 보증금을 증액하여 지급하였으나, 주택임대차보호법 제7조에서 정한 비율을 초과",
        "1. 임차인은 임대인이 요구하는 경우 보증금을 20% 증액하여 지급한다.", "described",
        [{"rule": "rent_increase", "contains": "20% 증액"}], {},
    ),
    (
        "KC-05", "klac_qa_1.csv", "임대차 계약이 묵시적 갱신이 된 후 임차인이 계약 해지통보를 하였습니다.",
        "1. 계약이 묵시적으로 갱신된 후 임차인이 중도에 해지하는 경우, 임차인은 임대인이 새로운 임차인을 구하는 데 드는 중개수수료를 부담한다.", "described",
        [{"rule": "implied_renewal_no_exit", "contains": "중개수수료를 부담"}], {"rent": "500,000", "deposit": "10,000,000", "down": "1,000,000"},
    ),
    (
        "KC-06", "klac_qa_1.csv", "乙집은 2015. 1. 1.부터 집주인 甲의 요구로 전입신고를 하지 않고",
        "1. 임차인은 임대인의 요구에 따라 전입신고를 하지 않기로 한다.", "described",
        [{"rule": "no_move_in_report", "contains": "전입신고를 하지 않기로"}], {},
    ),
    (
        "KC-07", "klac_qa_2.csv", "갑은 을로부터 을소유의 부동산을 임차하기로 하면서 ‘임차인의 월차임 연체에 대하여 월 5%",
        "1. 임차인의 월차임 연체에 대하여 월 5%(연 60%)의 연체료를 부담한다.\n2. 임차인의 월차임 연체 등을 이유로 계약을 해지한 경우 임차인은 임대인에게 임대차보증금의 10%를 위약금으로 지급한다.", "quoted",
        [{"rule": "heavy_penalty", "contains": "10%를 위약금"}], {"rent": "800,000", "deposit": "50,000,000", "down": "5,000,000"},
    ),
    (
        "KC-08", "klac_qa_1.csv", "저는 갑으로부터 A건물을 임차하면서 “임차인은 임대인의 승인하에 개축 또는 변조할 수 있으나",
        "1. 임차인은 임대인의 승인하에 개축 또는 변조할 수 있으나, 부동산의 반환기일 전에 임차인의 부담으로 원상복구키로 한다.", "quoted",
        # Valid (the tenant gives up claiming the costs): not an excessive restoration term.
        [], {},
    ),
    (
        "KC-09", "klac_qa_1.csv", "甲은 乙로부터 주택을 임차하여 각종 내부시설을 하였는데, 임대차 계약서상 임대차 종료 시",
        "1. 임대차 종료 시 임차인은 임차주택을 원상으로 복구하여 임대인에게 명도한다.", "described",
        [], {},
    ),
]


def contract(clause: str, values: dict[str, str]) -> str:
    filled = {"deposit": "100,000,000", "down": "10,000,000", "rent": "0", "term": "24개월", **values}
    text = BODY.format(**filled)
    if clause:
        text += "\n[특약사항]\n" + clause + "\n"
    return text + "\n임대인 성명 [이름] (인)\n임차인 성명 [이름] (인)\n"


def main() -> None:
    rows = {name: list(csv.DictReader((RAW / name).open(encoding="cp949"))) for name in SOURCES}
    with OUT.open("w", encoding="utf-8", newline="\n") as file:
        for case_id, name, starts, clause, made, expected, values in CASES:
            matches = [(index, row) for index, row in enumerate(rows[name]) if row["유사질문"].strip().startswith(starts)]
            if not matches:
                raise SystemExit(f"{case_id}: no question in {name} starts with {starts!r}")
            index, row = matches[0]
            text = contract(clause, values)
            for item in expected:
                assert item["contains"] in text, (case_id, item)
            file.write(
                json.dumps(
                    {
                        "id": case_id,
                        "note": f"공단 상담 {name.split('_')[-1][0]}차 {index}행, 특약 문구: {made}",
                        "text": text,
                        "expected": expected,
                        "reference": {
                            "source": "대한법률구조공단 법률상담 사례질문답변",
                            "url": SOURCES[name],
                            "file": name,
                            "row": index,
                            "category": row["법률분류"],
                            "question": row["유사질문"].strip(),
                            "answer": row["유사답변"].strip(),
                            "license": LICENSE,
                        },
                        "clause_source": made,
                        "reviewed": False,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
    print(f"{len(CASES)} cases -> {OUT}")


if __name__ == "__main__":
    main()
