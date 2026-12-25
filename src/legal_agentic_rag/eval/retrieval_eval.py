import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable

SearchFunction = Callable[[dict[str, Any], int], list[dict[str, Any]]]


def load_eval_set(path: Path) -> list[dict[str, Any]]:
    cases = []
    with path.open(encoding="utf-8") as source:
        for line_number, line in enumerate(source, start=1):
            if not line.strip():
                continue
            case = json.loads(line)
            missing = {"id", "category", "question", "answerable", "expected"} - case.keys()
            if missing:
                raise ValueError(
                    f"{path}:{line_number} is missing fields: {', '.join(sorted(missing))}"
                )
            if case["answerable"] and not case["expected"]:
                raise ValueError(f"{path}:{line_number} answerable case has no expected source")
            cases.append(case)
    return cases


def matches_expected(metadata: dict[str, Any], expected: dict[str, Any]) -> bool:
    """A result matches when it comes from the expected document and, if the
    expectation names an article, from that article."""
    if metadata.get("source_path") != expected["source_path"]:
        return False
    article_number = expected.get("article_number", "")
    return not article_number or metadata.get("article_number", "") == article_number


def first_hit_rank(
    results: list[dict[str, Any]], expected: list[dict[str, Any]]
) -> int | None:
    for rank, result in enumerate(results, start=1):
        metadata = result.get("metadata", {})
        if any(matches_expected(metadata, item) for item in expected):
            return rank
    return None


def evaluate_retrieval(
    cases: list[dict[str, Any]],
    search: SearchFunction,
    k: int = 10,
    cutoffs: tuple[int, ...] = (1, 5, 10),
) -> dict[str, Any]:
    """Score answerable cases by the rank of the first expected source."""
    per_case = []
    for case in cases:
        if not case["answerable"]:
            continue
        rank = first_hit_rank(search(case, k), case["expected"])
        per_case.append({"id": case["id"], "category": case["category"], "rank": rank})

    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in per_case:
        groups["all"].append(row)
        groups[row["category"]].append(row)
    summary = {}
    for name, rows in groups.items():
        summary[name] = {"cases": len(rows)}
        for cutoff in cutoffs:
            summary[name][f"hit@{cutoff}"] = round(
                sum(row["rank"] is not None and row["rank"] <= cutoff for row in rows)
                / len(rows),
                4,
            )
        summary[name]["mrr"] = round(
            sum(1 / row["rank"] for row in rows if row["rank"] is not None) / len(rows),
            4,
        )
    return {"summary": summary, "cases": per_case}


def cached_embeddings(client, model, questions, cache_path: Path) -> dict[str, list[float]]:
    """Embed questions once; later runs read them from a JSONL cache."""
    cache: dict[str, list[float]] = {}
    if cache_path.is_file():
        with cache_path.open(encoding="utf-8") as source:
            cache = {row["key"]: row["embedding"] for row in map(json.loads, source)}
    key = lambda question: hashlib.sha256(f"{model}\n{question}".encode()).hexdigest()
    missing = [question for question in dict.fromkeys(questions) if key(question) not in cache]
    if missing:
        response = client.embeddings.create(model=model, input=missing)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        with cache_path.open("a", encoding="utf-8") as output:
            for question, item in zip(missing, response.data):
                cache[key(question)] = item.embedding
                output.write(json.dumps({"key": key(question), "embedding": item.embedding}) + "\n")
    return {question: cache[key(question)] for question in questions}
