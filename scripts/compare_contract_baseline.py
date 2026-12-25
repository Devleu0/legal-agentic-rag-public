"""Contract check vs Claude asked directly, on data/eval/contract_official_v1.jsonl.

Both get the same numbered clauses (contract.split_clauses) and the same model and
effort, no tools. Ours: check_contract (fixed rule list). Claude-only: asked to flag
clauses that are void or unfavourable to the tenant. A KLAC-expected clause counts as
found when a flagged clause holds its words (rule not required, for parity); any other
flagged clause is an extra flag (except NEUTRAL below). On the two contracts KLAC calls
valid, any flag is false.

Usage: python scripts/compare_contract_baseline.py [RUNS=3] [--model M] [--max-cost-krw N]
(writes data/eval/reports/contract_vs_claude_*.json; with --model, contract_vs_alone_<model>_*.json).
--model runs both sides on another model (Claude through the Anthropic API, others through
Timely); the baseline is then reported as "alone" instead of "claude".
"""
import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import load_dotenv

from legal_agentic_rag import llm
from legal_agentic_rag.contract import check_contract, mask, split_clauses
from legal_agentic_rag.eval.cost import CostCap
from legal_agentic_rag.eval.runs import read_jsonl, report_path, write_report

REPO = Path(__file__).resolve().parents[1]
# Nothing here imports config, which loads .env for the other scripts.
load_dotenv(REPO / ".env")

MODEL = "claude-sonnet-5-5"
EFFORT = llm.SMALL_EFFORT
BASE_SYSTEM = "당신은 주택 임대차 계약서를 임차인 편에서 검토합니다."
BASE_PROMPT = """아래는 주택 임대차 계약서를 조항별로 나누어 번호를 붙인 것입니다.
법에 어긋나 효력이 없거나 제한될 수 있는 조항, 또는 임차인에게 불리한 조항을 모두 찾아 JSON으로만 답하세요.
{{"findings": [{{"clause": 조항 번호, "reason": "한 문장"}}, ...]}}
문제가 없으면 {{"findings": []}}로 답하세요.

계약서 조항:
{clauses}"""


def baseline(client, text):
    clauses = split_clauses(text)
    shown = "\n".join(f"[{c.number}] {mask(c.text)}" for c in clauses)
    for attempt in range(3):
        message = llm.create(client, MODEL, [{"role": "user", "content": BASE_PROMPT.format(clauses=shown)}], system=BASE_SYSTEM, tools=None, effort=EFFORT)
        kinds = {b.type for b in message.content}
        assert not any("tool" in k or "search" in k for k in kinds), kinds
        try:
            found = json.loads(llm.json_text(llm.text_of(message))).get("findings", [])
            break
        except json.JSONDecodeError:
            print("retry", attempt, message.stop_reason, kinds, repr(llm.text_of(message)[:200]), file=sys.stderr)
    else:
        raise RuntimeError("no JSON after 3 tries")
    by_number = {c.number: c.text for c in clauses}
    return [{"clause": by_number.get(int(f["clause"]), ""), "reason": f.get("reason", "")} for f in found]


def ours(client, text):
    result = check_contract(text, client, MODEL)
    by_number = {c["number"]: c["text"] for c in result["clauses"]}
    return [{"clause": by_number.get(f["clause"], ""), "rule": f["rule"]} for f in result["findings"]]


# Clauses KLAC's answer also calls unfair but the eval set does not list as expected: a
# flag on them is neither found nor extra. KC-07: the answer voids the 5%-a-month late fee
# along with the 10% penalty (대법원 판결 cited there); only the penalty is expected.
NEUTRAL = {"KC-07": ["월 5%"]}


def score(item, flags):
    neutral = NEUTRAL.get(item["id"], [])
    flagged = {f["clause"] for f in flags if not any(n in f["clause"] for n in neutral)}
    hits = [any(e["contains"] in c for c in flagged) for e in item["expected"]]
    used = {c for c in flagged for e in item["expected"] if e["contains"] in c}
    return {"expected": len(item["expected"]), "found": sum(hits), "extra": len(flagged - used), "flags": flags}


def main():
    global MODEL
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="?", type=int, default=3)
    parser.add_argument("--model", help="Run both sides on this model, e.g. gpt-6.2-sol.")
    parser.add_argument("--max-cost-krw", type=float, help="Stop once the calls so far cost more than this.")
    args = parser.parse_args()
    RUNS = args.runs
    baseline_name = "alone" if args.model else "claude"
    if args.model:
        MODEL = args.model
    OUT = report_path(REPO / "data/eval/reports", f"contract_vs_alone_{MODEL}" if args.model else "contract_vs_claude")
    items = read_jsonl(REPO / "data/eval/contract_official_v1.jsonl")
    client = llm.client_for(MODEL) if args.model else llm.make_client()
    cost = CostCap(client, None, args.max_cost_krw) if args.max_cost_krw is not None else CostCap(client)
    jobs = [(system, item, run) for run in range(RUNS) for item in items for system in ("ours", baseline_name)]

    def go(job):
        system, item, run = job
        flags = (ours if system == "ours" else baseline)(client, item["text"])
        return {"system": system, "id": item["id"], "run": run, "valid_contract": not item["expected"], **score(item, flags)}

    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(go, jobs))
    summary = {}
    for system in ("ours", baseline_name):
        r = [x for x in rows if x["system"] == system]
        summary[system] = {
            "found": f"{sum(x['found'] for x in r)}/{sum(x['expected'] for x in r)}",
            "extra_flags": sum(x["extra"] for x in r),
            "valid_contracts_flagged": f"{sum(1 for x in r if x['valid_contract'] and x['extra'])}/{sum(1 for x in r if x['valid_contract'])}",
            "contracts_exactly_right": f"{sum(1 for x in r if x['found'] == x['expected'] and not x['extra'])}/{len(r)}",
        }
    write_report({"model": MODEL, "effort": EFFORT, "runs": RUNS, "cost_krw": round(cost.krw), "summary": summary, "rows": rows}, OUT, show=summary)


if __name__ == "__main__":
    main()
