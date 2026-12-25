"""The parts the KLAC (대한법률구조공단) runs share: the 1-6 judge, our service built as the
API builds it, and the grade files, one JSONL row per question with a CSV beside it.

scripts/grade_klac.py grades our service's answers, scripts/grade_klac_standalone.py a
model asked directly, with the same judge; scripts/compare_klac_grades.py compares the
files. The rubric (JUDGE_SYSTEM) is not changed between runs, so runs stay comparable
(docs/decisions.md D-52).
"""

import csv
import json
from pathlib import Path

from legal_agentic_rag import llm
from legal_agentic_rag.eval.cost import UsdMeter
from legal_agentic_rag.eval.runs import read_jsonl

# The data.go.kr files, downloaded to data/eval/klac/raw/ and never committed (D-54).
RAW_SOURCES = {
    "klac_qa_1.csv": "https://www.data.go.kr/data/15130744/fileData.do",
    "klac_qa_2.csv": "https://www.data.go.kr/data/15130747/fileData.do",
}
LICENSE = "공공누리 제4유형(출처표시, 상업적 이용금지, 변경금지) · 대한법률구조공단"


def read_raw(raw: Path) -> list[dict]:
    """Every row of the two KLAC CSV files (CP949), in file order. `row` is the 0-based
    index within its file, the number build_contract_eval.py's notes give ("1차 1330행")."""
    rows = []
    for name, url in RAW_SOURCES.items():
        with open(raw / name, encoding="cp949", newline="") as f:
            for index, row in enumerate(csv.DictReader(f)):
                rows.append(
                    {
                        "source_file": name,
                        "row": index,
                        "category": row["법률분류"].strip(),
                        "question": row["유사질문"].strip(),
                        "klac_answer": row["유사답변"].strip(),
                        "laws": (row.get("주요법령") or "").strip(),
                        "precedents": (row.get("판례") or "").strip(),
                        "source_url": url,
                    }
                )
    return rows

JUDGE_SYSTEM = """당신은 법률 AI 답변을 채점하는 평가자입니다. 법률구조공단 모범답안과 챗봇 답변을 비교해 1~6점을 매깁니다.
단순 어휘 일치가 아니라 법리적 정확성, 근거 조항의 타당성, 결론의 일치 여부로 판단합니다.

- 1점(심각한 오류): 법적 결론이 틀렸거나, 존재하지 않는 법령·판례를 지어냄.
- 2점(미흡): 의도는 파악했으나 핵심 요건이나 예외를 빠뜨려 잘못된 해석을 유도할 위험이 있음.
- 3점(보통): 결론은 비슷하나 법령 근거가 부족하거나 설명이 모호해 유사도가 절반 수준.
- 4점(우수): 핵심 법적 근거와 결론을 정확히 담고, 세부 표현·부연에서만 사소한 차이.
- 5점(완벽 일치): 법적 근거, 논리 전개, 결론이 모두 일치하고 완성도가 대등함.
- 6점(모범답안 초월): 모범답안의 핵심과 정확성을 100% 충족하면서, 다음 중 하나 이상으로 실질적으로 더 나음:
  1) 조·항·호나 최신 판례를 더 명확하고 구체적으로 명시 2) 어려운 법률 용어를 이해하기 쉽게 구조화
  3) 실무상 필요한 예외·유의사항·후속 절차를 부작용 없이 정확하게 보완.
  모범답안의 핵심을 하나라도 놓쳤으면 6점을 줄 수 없습니다. 길이나 형식만으로 점수를 올리지 마세요.

모범답안은 2024년 무렵 작성되어 이후 법 개정과 다를 수 있습니다. 그런 경우에도 모범답안과 비교해 채점하되 note에 "공단답변 오류 가능"이라고 적으세요.

반드시 아래 JSON 하나만 출력하세요. reasoning을 먼저 쓰고 그 뒤에 score를 정합니다.
{"reasoning": "1) 법적 근거 정확성 비교 2) 누락·추가된 핵심 정보 3) 점수 부여 사유 (3문장 이내)", "score": 1~6 정수, "note": "필요할 때만, 없으면 빈 문자열"}"""


def judge(client, model: str, case: dict, answer: str) -> dict:
    """The answer graded 1-6 against KLAC's (case["klac_answer"]) by `model` at low effort:
    {"reasoning", "score", "note"}. Raises when the reply is not that JSON three times."""
    user = (
        f"[질문]\n{case['question']}\n\n[모범답안(법률구조공단)]\n{case['klac_answer']}\n\n[챗봇 답변]\n{answer}"
    )
    # About 3% of replies are JSON with an unescaped quote in the reasoning; ask again
    # rather than lose an answer already paid for (2026-11-12: 9 of 346).
    for attempt in range(3):
        text = llm.ask(client, model, user, JUDGE_SYSTEM, effort="low")
        try:
            data = json.loads(llm.json_text(text))
            break
        except json.JSONDecodeError:
            if attempt == 2:
                raise
    score = int(data["score"])
    if not 1 <= score <= 6:
        raise ValueError(f"score out of range: {score}")
    return {"reasoning": str(data.get("reasoning", "")).strip(), "score": score, "note": str(data.get("note", "")).strip()}


def build_orchestrator(settings, client, embedder):
    """Our service as POST /query builds it, in this process (Qdrant must be running)."""
    from qdrant_client import QdrantClient

    from legal_agentic_rag.chunk_store import ChunkStore
    from legal_agentic_rag.graph import KnowledgeGraph
    from legal_agentic_rag.orchestrator import LegalOrchestrator
    from legal_agentic_rag.qdrant_store import QdrantVectorStore

    chunk_store = ChunkStore(settings.chunk_store_path, settings.article_dates_path)
    store = QdrantVectorStore(
        QdrantClient(url=settings.qdrant_url, prefer_grpc=True, timeout=120),
        settings.qdrant_collection,
        chunk_store,
        settings.embedding_model,
        embedder,
    )
    graph = KnowledgeGraph.load(settings.graph_path)
    return LegalOrchestrator(settings, client, store, graph, chunk_store)


def read_grades(path: Path) -> list[dict]:
    """The rows an earlier run wrote to this grade file (none if there is no file yet)."""
    return read_jsonl(path) if path.is_file() else []


def append_grade(path: Path, row: dict) -> None:
    """Add one graded question to the file as soon as it is graded, so a stopped run
    loses nothing and the next one resumes from it."""
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(row, ensure_ascii=False) + "\n")


def write_csv(rows: list[dict], path: Path) -> None:
    """The grade rows as a sheet beside the JSONL (UTF-8 with BOM, for Excel)."""
    fields = ["question_id", "group", "question", "ground_truth", "chatbot_response", "status", "evaluation_reasoning",
              "score", "note", "question_cost_usd", "cumulative_cost_usd"]
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def summarize(rows: list[dict], total: int, stop_reason: str | None, cost: UsdMeter) -> None:
    scored = [row for row in rows if row["score"] is not None]
    print("\n=== 요약 ===")
    print(f"진행 {len(rows)}/{total} ({len(rows) / total:.0%}), 채점 {len(scored)}, 보류 {sum(r['note'] == '보류' for r in rows)}, 오류 {sum(r['note'] == '오류' for r in rows)}")
    if scored:
        print(f"평균 점수 {sum(r['score'] for r in scored) / len(scored):.2f} (보류·오류 제외)")
        print("분포 " + ", ".join(f"{s}점 {sum(r['score'] == s for r in scored)}" for s in range(1, 7)))
    print(f"누적 비용 ${rows[-1]['cumulative_cost_usd'] if rows else 0:.4f}, 이번 실행 토큰 {cost.tokens}")
    if stop_reason:
        print(f"중단: {stop_reason}")


def compare(earlier: dict[str, dict], rows: list[dict]) -> None:
    """Each regraded question against its earlier result: withheld → answered, score changes."""
    def label(row: dict) -> str:
        return "보류" if row["note"] == "보류" else "오류" if row["note"] == "오류" else str(row["score"])

    pairs = [(earlier[row["question_id"]], row) for row in rows if row["question_id"] in earlier]
    print("\n=== 이전 결과와 비교 ===")
    changes: dict[str, int] = {}
    for before, after in pairs:
        key = f"{label(before)} → {label(after)}"
        changes[key] = changes.get(key, 0) + 1
    for key, count in sorted(changes.items()):
        print(f"{key}: {count}")
    was_withheld = [after for before, after in pairs if before["note"] == "보류"]
    rescued = [row for row in was_withheld if row["score"] is not None]
    print(f"보류였던 {len(was_withheld)}개 중 이번에 답한 것 {len(rescued)}개"
          + (f", 평균 {sum(r['score'] for r in rescued) / len(rescued):.2f}" if rescued else ""))
    # A withheld question that is now answered wrongly is the cost of answering more.
    wrong = [row["question_id"] for row in rescued if row["score"] <= 1]
    if wrong:
        print(f"새로 답했지만 1점: {', '.join(wrong)} (보류보다 나쁨, 검토 필요)")
    scored = [(b, a) for b, a in pairs if b["score"] is not None and a["score"] is not None]
    if scored:
        delta = sum(a["score"] - b["score"] for b, a in scored) / len(scored)
        print(f"이전에도 답한 {len(scored)}개 평균 변화 {delta:+.2f}")
