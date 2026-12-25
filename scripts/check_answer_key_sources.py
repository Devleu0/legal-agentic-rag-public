"""Check the sources attached to the case scenarios' answer key and write the sheet a
teammate fills in (data/eval/answer_key_check.csv).

Every action, wrong claim and deadline in data/eval/case_scenarios.jsonl carries
"sources": the article of law (checked against our own article text) and official
guide pages (찾기쉬운 생활법령정보, 고용노동부, 대한법률구조공단, 주택도시보증공사, 법원 …)
with a quote of at most 15 words. An item none of whose sources says it directly has
"unsourced": true and stays in the key.

This script, for each source:
- law: finds the quote in the article as our data holds it;
- guide: downloads the page and finds the quote in its text (--offline skips this).

It writes one row per source (and per unsourced item) with what the code found, and an
empty 확인 column: a person with no legal training only has to open the URL and say
whether the quoted sentence is there and says what the item says. Marks already in
the sheet are kept when it is written again.

    python scripts/check_answer_key_sources.py
"""

import argparse
import csv
import html
import logging
import re
from pathlib import Path

import httpx

from legal_agentic_rag.articles import lookup_articles
from legal_agentic_rag.chunk_store import ChunkStore
from legal_agentic_rag.config import get_settings
from legal_agentic_rag.eval.scenarios import load_scenarios
from legal_agentic_rag.graph import KnowledgeGraph

KIND = {"action": "할 일", "wrong": "틀린 주장", "deadline": "기한"}
QUESTION = {
    "action": "인용 문장이 그 페이지에 있고, 이 할 일(안내)이 맞다고 뒷받침하나요?",
    "wrong": "인용 문장이 그 페이지에 있고, 이 주장이 틀렸다는 것을 보여 주나요?",
    "deadline": "인용 문장이 그 페이지에 있고, 이 날짜를 계산하는 규칙을 말하나요?",
}
MARKS = ("확인(O/X)", "메모")
MAX_WORDS = 15


def normalize(text: str) -> str:
    text = text.replace("**", "").replace("\\.", ".")
    return " ".join(text.split())


def page_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
    return normalize(html.unescape(re.sub(r"<[^>]+>", " ", raw)))


def items(scenarios: list[dict]):
    """(scenario, kind, item id, item text, item dict) for every answer key item."""
    for scenario in scenarios:
        for kind, part in (("action", "actions"), ("wrong", "wrong")):
            for item in scenario.get(part, []):
                yield scenario, kind, item["id"], item["text"], item
        for date in scenario.get("deadlines", []):
            entry = (scenario.get("deadline_sources") or {}).get(date, {})
            yield scenario, "deadline", date, entry.get("rule", f"기한 {date}"), entry


class Checker:
    def __init__(self, offline: bool):
        settings = get_settings()
        self.chunk_store = ChunkStore(settings.chunk_store_path)
        self.graph = KnowledgeGraph.load(settings.graph_path)
        self.offline = offline
        self.pages: dict[str, str | None] = {}
        self.client = httpx.Client(timeout=20, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})

    def law(self, title: str, quote: str) -> str:
        found = lookup_articles(title, self.graph, self.chunk_store)["articles"]
        dates = [v["effective_date"] for a in found[:1] for v in a["versions"] if normalize(quote) in normalize(v["text"])]
        return f"문장 있음(우리 자료, 시행 {dates[0]})" if dates else "못 찾음(우리 자료)"

    def guide(self, url: str, quote: str) -> str:
        if self.offline:
            return "확인 안 함"
        if url not in self.pages:
            try:
                response = self.client.get(url)
                response.raise_for_status()
                self.pages[url] = page_text(response.text)
            except httpx.HTTPError as error:
                logging.warning("could not read %s: %s", url, error)
                self.pages[url] = None
        text = self.pages[url]
        if text is None:
            return "페이지 열기 실패"
        return "문장 있음" if normalize(quote) in text else "못 찾음"

    def check(self, source: dict) -> str:
        if len(source["quote"].split()) > MAX_WORDS:
            return f"인용이 {MAX_WORDS}어절보다 김"
        return self.law(source["title"], source["quote"]) if source["type"] == "law" else self.guide(source["url"], source["quote"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scenarios", default="data/eval/case_scenarios.jsonl")
    parser.add_argument("--output", default="data/eval/answer_key_check.csv")
    parser.add_argument("--offline", action="store_true", help="Do not download guide pages.")
    args = parser.parse_args()

    output = Path(args.output)
    kept = {}
    if output.is_file():
        with output.open(encoding="utf-8-sig") as file:
            for row in csv.DictReader(file):
                kept[(row["시나리오"], row["종류"], row["항목"], row["URL"], row["인용"])] = {m: row.get(m, "") for m in MARKS}

    checker = Checker(args.offline)
    rows, counts = [], {"items": 0, "direct": 0, "unsourced": 0, "sources": 0, "found": 0}
    for scenario, kind, item_id, text, item in items(load_scenarios(Path(args.scenarios))):
        sources = item.get("sources", [])
        counts["items"] += 1
        counts["direct"] += any(s.get("supports") == "direct" for s in sources)
        counts["unsourced"] += bool(item.get("unsourced")) or not sources
        base = {
            "번호": 0,
            "시나리오": scenario["id"],
            "종류": KIND[kind],
            "항목": item_id,
            "항목 내용": text,
            "확인할 것": QUESTION[kind],
        }
        if not sources or item.get("unsourced"):
            note = "공식 근거를 아직 못 찾음" + (" (아래 출처는 일부만 뒷받침)" if sources else "")
            rows.append({**base, "근거 종류": "-", "출처": note, "URL": "", "인용": "", "뒷받침 정도": "", "자동 확인": "", **{m: "" for m in MARKS}})
        for source in sources:
            counts["sources"] += 1
            found = checker.check(source)
            counts["found"] += found.startswith("문장 있음")
            row = {
                **base,
                "근거 종류": "법 조문" if source["type"] == "law" else "공식 안내",
                "출처": source["title"] + (f" ({source['note']})" if source.get("note") else ""),
                "URL": source["url"],
                "인용": source["quote"],
                "뒷받침 정도": "직접" if source.get("supports") == "direct" else "일부",
                "자동 확인": found,
            }
            row.update(kept.get((row["시나리오"], row["종류"], row["항목"], row["URL"], row["인용"]), {m: "" for m in MARKS}))
            rows.append(row)
    for number, row in enumerate(rows, start=1):
        row["번호"] = number
    with output.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(
        f"항목 {counts['items']}개 중 직접 근거 있음 {counts['direct']}, 근거 못 찾음 {counts['unsourced']}; "
        f"출처 {counts['sources']}개 중 인용 문장을 찾음 {counts['found']}. → {output}"
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    main()
