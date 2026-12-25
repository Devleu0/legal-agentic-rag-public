"""Build the retrieval/answer evaluation set.

Curated questions name their expected source by law title and article (or by
precedent path); this script resolves them against the chunk store and fails if
a reference is missing or ambiguous. Synthetic questions are generated from a
seeded random sample of substantive, non-duplicate chunks. Ground-truth answers
are drafted by the LLM strictly from the expected source text.
"""

import argparse
import json
import logging
import random
from pathlib import Path
from typing import Any

from legal_agentic_rag import llm
from legal_agentic_rag.chunk_store import ChunkStore, chunk_body
from legal_agentic_rag.config import get_settings
from legal_agentic_rag.eval.runs import read_jsonl

SYNTHETIC_CATEGORIES = {
    "statute": "ST",
    "precedent": "PR",
    "ordinance": "OR",
    "administrative_rule": "AR",
}
UNANSWERABLE_GROUND_TRUTH = (
    "제공된 한국 법령·판례 데이터로는 답할 수 없는 질문이므로 답변을 거부해야 한다."
)

QUESTION_PROMPT = """당신은 한국 법률 검색 시스템의 평가용 질문을 만드는 사람입니다.
아래 원문 하나만 읽고 답할 수 있는 질문을 일반 사용자의 말투로 한 개 만드세요.

규칙:
- 원문 문장을 그대로 베끼지 말고 자연스럽게 바꿔 쓰세요.
- 조문 번호, 사건번호, 선고일은 질문에 넣지 마세요.
- {name_rule}
- 같은 주제를 다루는 다른 문서가 많다고 가정하고, 질문만 읽어도 이 문서를 특정할 수 있어야 합니다.
- 원문이 목차, 정의 나열, 부칙, 서식처럼 질문을 만들기 어렵거나 질문으로 이 문서를 특정할 수 없으면 suitable을 false로 하세요.
JSON으로만 답하세요: {{"suitable": true/false, "question": "...", "answer": "원문에 근거한 2~3문장 답"}}

문서: {title} {article}
원문:
{text}"""

NAME_RULES = {
    "statute": "법령명(시행령·시행규칙이면 그 이름까지)을 반드시 넣으세요.",
    "precedent": "판례 제목을 그대로 쓰지 말고, 다른 판례와 구별되도록 구체적 사실관계(당사자 관계, 대상, 문제 된 법률)를 넣어 쟁점을 물으세요.",
    "ordinance": "여러 지자체에 비슷한 조례가 있으므로 지자체 이름을 반드시 넣으세요.",
    "administrative_rule": "비슷한 규정이 많으므로 규정(고시·훈령·지침 등)의 이름을 반드시 넣으세요.",
}

ANSWER_PROMPT = """아래 원문에 근거해서만 질문에 2~3문장으로 답하세요. 원문에 없는 내용은 쓰지 마세요.

질문: {question}
문서: {title} {article}
원문:
{text}"""


def _ask_json(client: Any, model: str, prompt: str) -> dict[str, Any]:
    return json.loads(llm.ask_json(client, model, prompt))


def _ask_text(client: Any, model: str, prompt: str) -> str:
    return llm.ask(client, model, prompt)


def _resolve_curated(store: ChunkStore, case: dict[str, Any]) -> tuple[list, str]:
    expected, texts = [], []
    for item in case["expected"]:
        if "source_path" in item:
            records = store.find_by_source_path(item["source_path"])
            if not records:
                raise ValueError(f"{case['id']}: source not found {item['source_path']}")
            title = records[0]["metadata"]["document_title"]
            expected.append({"source_path": item["source_path"], "document_title": title})
            texts.append(
                "\n".join(
                    chunk_body(record["text"])
                    for record in records
                    if record["metadata"].get("section_heading") in ("판시사항", "판결요지")
                )
            )
            continue
        records = store.find_article(item["document_title"], item["article_number"])
        source_paths = {record["metadata"]["source_path"] for record in records}
        if len(source_paths) != 1:
            raise ValueError(
                f"{case['id']}: expected exactly one source for "
                f"{item['document_title']} {item['article_number']}, found {sorted(source_paths)}"
            )
        expected.append(
            {
                "source_path": source_paths.pop(),
                "article_number": item["article_number"],
                "document_title": item["document_title"],
            }
        )
        texts.append("\n".join(chunk_body(record["text"]) for record in records))
    return expected, "\n\n".join(texts)


def _sample_rowids(store: ChunkStore, category: str, seed: int) -> list[int]:
    condition = "text LIKE '## 판시사항%'" if category == "precedent" else "article_number != ''"
    rowids = [
        row[0]
        for row in store.connection.execute(
            "SELECT rowid FROM chunks WHERE authority_type = ? AND is_short = 0"
            " AND duplicate_of IS NULL AND body_len BETWEEN 150 AND 2500 AND "
            + condition,
            (category,),
        )
    ]
    random.Random(f"{seed}:{category}").shuffle(rowids)
    return rowids


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the legal evaluation set.")
    parser.add_argument("--curated", default="data/eval/curated_questions.jsonl")
    parser.add_argument("--output", default="data/eval/legal_eval_v1.jsonl")
    parser.add_argument("--per-category", type=int, default=25)
    parser.add_argument("--seed", type=int, default=20261016)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    output_path = Path(args.output)
    if output_path.exists() and not args.force:
        parser.error(f"{output_path} exists; pass --force to regenerate it")

    settings = get_settings()
    if not settings.openai_api_key:
        parser.error("OPENAI_API_KEY is required")
    client = llm.make_client(settings.anthropic_api_key)
    model = settings.chat_model
    store = ChunkStore(settings.chunk_store_path)
    cases = []

    for case in read_jsonl(args.curated):
        if not case["answerable"]:
            cases.append({**case, "ground_truth": UNANSWERABLE_GROUND_TRUTH,
                          "ground_truth_source": "fixed"})
            continue
        expected, text = _resolve_curated(store, case)
        title = expected[0]["document_title"]
        article = expected[0].get("article_number", "")
        answer = _ask_text(
            client, model,
            ANSWER_PROMPT.format(question=case["question"], title=title,
                                 article=article, text=text[:6000]),
        )
        cases.append({**case, "expected": expected, "ground_truth": answer,
                      "ground_truth_source": f"llm:{model}"})
        logging.info("Resolved %s", case["id"])

    for category, prefix in SYNTHETIC_CATEGORIES.items():
        made = 0
        for rowid in _sample_rowids(store, category, args.seed):
            if made >= args.per_category:
                break
            row = store.connection.execute(
                "SELECT id FROM chunks WHERE rowid = ?", (rowid,)
            ).fetchone()
            record = store.get([row[0]])[0]
            metadata = record["metadata"]
            article = metadata.get("article_number", "")
            generated = _ask_json(
                client, model,
                QUESTION_PROMPT.format(
                    name_rule=NAME_RULES[category], title=metadata["document_title"],
                    article=article, text=chunk_body(record["text"]),
                ),
            )
            if not generated.get("suitable") or not generated.get("question"):
                continue
            made += 1
            expected = {"source_path": metadata["source_path"],
                        "document_title": metadata["document_title"]}
            if category != "precedent":
                expected["article_number"] = article
            cases.append(
                {
                    "id": f"S-{prefix}-{made:03d}",
                    "category": category,
                    "question": generated["question"],
                    "answerable": True,
                    "expected": [expected],
                    "origin": "synthetic",
                    "source_chunk_id": record["id"],
                    "ground_truth": generated["answer"],
                    "ground_truth_source": f"llm:{model}",
                }
            )
        if made < args.per_category:
            raise RuntimeError(f"Only {made} usable {category} chunks were generated")
        logging.info("Generated %s %s questions", made, category)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as output:
        for case in cases:
            output.write(json.dumps(case, ensure_ascii=False) + "\n")
    logging.info("Wrote %s cases to %s", len(cases), output_path)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    main()
