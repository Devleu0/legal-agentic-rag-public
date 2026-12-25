"""Measure the contract check (contract.py) on data/eval/contract_official_v1.jsonl.

That set's answers come from KLAC consultations; data/eval/contract_v1.jsonl, written
by the rules' author, is an easier test kept as a record (docs/decisions.md D-48).

Each contract lists the findings it should get: a rule and words of the clause it is
in. A finding counts as found when the check gives that rule on a clause holding
those words; any other finding is a false one. A contract that should get none and
gets one is a false alarm a tenant would see.

Calls the real model once per contract (CHAT_MODEL, the same call the API makes) and
records the tokens used. With --runs N each contract is checked N times, to see how
much the picks move between runs.

  python scripts/evaluate_contract.py [--eval-set …] [--runs 1] [--max-cost-krw 2000]
"""

import argparse
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from legal_agentic_rag import llm
from legal_agentic_rag.config import get_settings
from legal_agentic_rag.contract import RULES, check_contract
from legal_agentic_rag.eval.cost import CostCap
from legal_agentic_rag.eval.runs import read_jsonl, report_path, write_report

ROOT = Path(__file__).resolve().parents[1]


def score(item: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    clauses = {clause["number"]: clause["text"] for clause in result["clauses"]}
    got = [(finding["rule"], clauses.get(finding["clause"], ""), finding["quote"]) for finding in result["findings"]]
    matched: set[int] = set()
    rows = []
    for expected in item["expected"]:
        hit = next(
            (index for index, (rule, clause, _) in enumerate(got) if rule == expected["rule"] and expected["contains"] in clause and index not in matched),
            None,
        )
        if hit is not None:
            matched.add(hit)
        rows.append({**expected, "found": hit is not None})
    false = [{"rule": rule, "clause": clause, "quote": quote} for index, (rule, clause, quote) in enumerate(got) if index not in matched]
    return {"expected": rows, "false": false}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--eval-set", type=Path, default=ROOT / "data" / "eval" / "contract_official_v1.jsonl")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--max-cost-krw", type=float, default=2000)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "data" / "eval" / "reports")
    args = parser.parse_args()

    settings = get_settings()
    client = llm.make_client(settings.anthropic_api_key)
    # Priced from the shared table (an estimate; the bill is what counts). No cap inside:
    # the loop below stops between contracts, so the report is still written.
    cost = CostCap(client)
    items = read_jsonl(args.eval_set)

    results = []
    stopped = False
    for run in range(1, args.runs + 1):
        for item in items:
            if cost.krw > args.max_cost_krw:
                stopped = True
                break
            result = check_contract(item["text"], client, settings.chat_model)
            scored = score(item, result)
            results.append({"id": item["id"], "run": run, "note": item["note"], **scored})
            marks = " ".join(("O" if row["found"] else "X") + row["rule"] for row in scored["expected"]) or "-"
            print(f"run {run} {item['id']} expected: {marks} | false: {[f['rule'] for f in scored['false']]}", flush=True)
        if stopped:
            break

    expected = [row for result in results for row in result["expected"]]
    found = sum(row["found"] for row in expected)
    false = [finding for result in results for finding in result["false"]]
    clean = [result for result in results if not result["expected"]]
    per_rule = {
        rule.id: {
            "expected": sum(row["rule"] == rule.id for row in expected),
            "found": sum(row["rule"] == rule.id and row["found"] for row in expected),
            "false": sum(finding["rule"] == rule.id for finding in false),
        }
        for rule in RULES
    }
    summary = {
        "contracts_checked": len(results),
        "expected_findings": len(expected),
        "found": found,
        "missed": len(expected) - found,
        "false_findings": len(false),
        "false_by_rule": dict(Counter(finding["rule"] for finding in false)),
        "clean_contracts": len(clean),
        "clean_contracts_with_a_finding": sum(bool(result["false"]) for result in clean),
        "input_tokens": cost.input_tokens,
        "output_tokens": cost.output_tokens,
        "estimated_cost_krw": round(cost.krw),
        "stopped_at_cost_cap": stopped,
    }
    report = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "eval_set": str(args.eval_set.relative_to(ROOT)) if args.eval_set.is_relative_to(ROOT) else str(args.eval_set),
        "model": settings.chat_model,
        "runs": args.runs,
        "summary": summary,
        "per_rule": per_rule,
        "results": results,
    }
    path = write_report(report, report_path(args.output_dir, "contract"), indent=2, show=summary)
    print(f"report: {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
