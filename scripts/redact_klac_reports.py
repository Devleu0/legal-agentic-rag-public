"""Copy evaluation reports that hold KLAC consultation text into data/eval/reports/ with that
text replaced by a hash (D-54), the way the 2026-11-25 reports were committed. No model is
called.

In every case whose id starts with a KLAC prefix (H2-KL), the question and the rewritten
search query (interpretation.query) become "[공단 상담 질문 비공개 · sha256:<first 16 hex>]",
the hash taken over the replaced text. Paths in the report that point into the git-ignored
data/eval/klac/reports/ are pointed at the redacted copies. The full reports stay where
they are and are not committed.

    python scripts\\redact_klac_reports.py data\\eval\\klac\\reports\\trust_X.json data\\eval\\klac\\reports\\compare_Y.json ...
"""

import argparse
import hashlib
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
KLAC_PREFIXES = ("H2-KL",)
PRIVATE = "data/eval/klac/reports/"
PUBLIC = "data/eval/reports/"
NOTE = "공단(KLAC) 상담 사례의 질문과 바꿔 쓴 검색어를 해시로 바꿈(D-54). 원본은 data/eval/klac/reports/(커밋 안 함)"


def marker(text: str) -> str:
    return f"[공단 상담 질문 비공개 · sha256:{hashlib.sha256(text.encode()).hexdigest()[:16]}]"


def redact_case(case: dict) -> dict:
    if not str(case.get("id", "")).startswith(KLAC_PREFIXES):
        return case
    case = dict(case)
    if isinstance(case.get("question"), str):
        case["question"] = marker(case["question"])
    interpretation = case.get("interpretation")
    if isinstance(interpretation, dict) and isinstance(interpretation.get("query"), str):
        case["interpretation"] = interpretation | {"query": marker(interpretation["query"])}
    return case


def repoint(value):
    """Paths into the private folder, pointed at the public copies."""
    if isinstance(value, str):
        return value.replace(PRIVATE, PUBLIC).replace(PRIVATE.replace("/", "\\"), PUBLIC.replace("/", "\\"))
    if isinstance(value, dict):
        return {k: repoint(v) for k, v in value.items()}
    if isinstance(value, list):
        return [repoint(v) for v in value]
    return value


def redact(report: dict) -> dict:
    cases = [redact_case(c) for c in report.get("cases", [])]
    top = {k: repoint(v) for k, v in report.items() if k != "cases"}
    return top | {"redacted": NOTE, "cases": cases}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("reports", nargs="+")
    parser.add_argument("--output-dir", default=str(REPO / PUBLIC))
    args = parser.parse_args()
    for path in map(Path, args.reports):
        out = Path(args.output_dir) / path.name
        report = json.loads(path.read_text(encoding="utf-8"))
        out.write_text(json.dumps(redact(report), ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{path} -> {out}")


if __name__ == "__main__":
    main()
