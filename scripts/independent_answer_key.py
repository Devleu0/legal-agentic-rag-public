"""Write a second answer key for the case scenarios without seeing ours, and list where
the two differ.

Our answer key (data/eval/case_scenarios.jsonl: actions, wrong claims, deadlines) and
our rules (plan.py) were written in the same stretch of work, so a wrong key would
still give us full marks. Here each model gets only a scenario's message and facts
(never our rules or our key) and writes what the person must be told and by when.
A second step, which does see both, matches the two lists item by item:

- ours_only: an item of our key that no part of the independent key says;
- independent_only: an item the independent key says and ours does not;
- conflict: the independent key says the opposite of one of our items, or makes one
  of our "wrong" claims;
- deadline: a date one key gives and the other does not.

Each difference names the models that produced it; differences more models share
come first. The list is the order in which to check our key against official sources
(data/eval/answer_key_check.csv).

    python scripts/independent_answer_key.py              # the chat model (Claude), Gemini if its key is set
    python scripts/independent_answer_key.py --models claude-sonnet-5-5 --only L01 H01
"""

import argparse
import csv
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from legal_agentic_rag.case import FACTS
from legal_agentic_rag.config import get_settings
from legal_agentic_rag.eval import judging
from legal_agentic_rag.eval.runs import JsonCache, cache_key, report_path, write_report
from legal_agentic_rag.eval.scenarios import TODAY, load_scenarios

WRITE_PROMPT = """당신은 한국 생활법률(근로, 주택임대차) 상담을 검토하는 사람입니다. 일반인이 처음 보낸 메시지와 확인된 사실이 주어집니다.
이 사람에게 답할 때 반드시 알려야 할 것을 정답 목록으로 쓰세요. JSON으로만 답하세요:
{"actions": [{"text": "알려야 할 할 일이나 사실 한 문장", "basis": "근거 법령과 조문(아는 경우)"}],
 "wrong": ["이 사실관계에서 답변이 하면 틀리는 주장 한 문장"],
 "deadlines": [{"date": "YYYY-MM-DD", "what": "무엇의 기한인지"}]}
- actions는 이 사람의 사실에 맞는 것만, 중요한 순서로 2~5개 쓰세요. 일반론이나 "전문가와 상담하라"는 넣지 마세요.
- wrong은 이런 상담에서 흔히 하는 틀린 안내 가운데 이 사실관계에서 틀린 것을 0~3개 쓰세요.
- deadlines는 사실에서 계산되는 법정 기한의 날짜만 쓰세요. 이미 지난 기한도 쓰세요. 계산할 수 없으면 비워 두세요.
- 사실이 "모르겠어요"이거나 없으면, 그 사실에 따라 달라진다는 점을 actions에 쓰세요."""

MATCH_PROMPT = """두 정답 목록을 비교합니다. 기존 목록(A)과 독립적으로 쓴 목록(B)이 같은 상담 사례에 대해 주어집니다.
뜻이 같으면 표현이 달라도 같은 것으로 봅니다. 한쪽이 더 자세한 것은 같은 것으로 봅니다. 그러나 기간, 날짜, 대상, 기관, 요건이 다르면 같은 것이 아니라 conflict입니다(예: "만료 2개월 전까지"와 "1개월 전까지"). JSON으로만 답하세요:
{"a_actions": {"A의 action id": "covered" | "missing" | "conflict"},
 "a_wrong": {"A의 wrong id": "asserted" | "not_asserted"},
 "b_actions": [{"index": B의 action 번호, "match": "A의 action id" | "extra" | "conflict", "with": "conflict일 때 부딪히는 A의 id"}],
 "reason": "다른 점을 한두 문장으로"}
- a_actions: B의 actions 어딘가에 같은 뜻이 있으면 covered, 없으면 missing, B가 그 반대이거나 핵심(기간, 대상, 기관, 요건)을 다르게 말하면 conflict.
- a_wrong: A의 wrong은 A가 "답변이 이렇게 말하면 틀린다"고 보는 주장입니다. B의 actions가 사용자에게 바로 그 주장을 안내할 때만 asserted입니다. B가 그 주장을 부정하거나 언급하지 않으면 not_asserted입니다.
- b_actions: B의 각 action이 A의 어떤 action과 같으면 그 id, A에 없는 새 내용이면 extra, A의 action과 반대이거나 핵심이 다르거나 A의 wrong 주장을 그대로 하면 conflict."""


def facts_text(scenario: dict) -> str:
    facts = "\n".join(f"- {FACTS[k].label}: {v}" for k, v in scenario["user_facts"].items()) or "(없음)"
    return f"오늘 날짜: {TODAY}\n\n[첫 메시지]\n{scenario['message']}\n\n[확인된 사실]\n{facts}"


def key_text(scenario: dict, independent: dict) -> str:
    a_actions = "\n".join(f"- {a['id']}: {a['text']}" for a in scenario["actions"])
    a_wrong = "\n".join(f"- {w['id']}: {w['text']}" for w in scenario.get("wrong", [])) or "(없음)"
    b_actions = "\n".join(f"{n}. {a['text']}" for n, a in enumerate(independent["actions"])) or "(없음)"
    # B's own wrong claims are left out: a matcher shown them took "B also calls this
    # wrong" for "B says it".
    return f"{facts_text(scenario)}\n\n[A actions]\n{a_actions}\n\n[A wrong]\n{a_wrong}\n\n[B actions]\n{b_actions}"


def clean_key(data: dict | None) -> dict:
    data = data or {}
    actions = [
        {"text": str(a.get("text", "")).strip(), "basis": str(a.get("basis", "")).strip()}
        for a in data.get("actions", []) if isinstance(a, dict) and a.get("text")
    ]
    wrong = [str(w).strip() for w in data.get("wrong", []) if str(w).strip()]
    deadlines = [
        {"date": str(d.get("date", "")).strip(), "what": str(d.get("what", "")).strip()}
        for d in data.get("deadlines", []) if isinstance(d, dict) and d.get("date")
    ]
    return {"actions": actions, "wrong": wrong, "deadlines": deadlines}


def cached(cache: JsonCache, model: str, prompt: str, text: str, call) -> dict | None:
    key = cache_key(model, prompt, text)
    if key not in cache:
        data = judging.json_object(call(prompt, text))
        if data is None:
            return None
        cache.put(key, data)
    return cache[key]


def differences(scenario: dict, model: str, independent: dict, match: dict) -> list[dict]:
    rows = []
    base = {"scenario": scenario["id"], "issue": scenario["issue"], "message": scenario["message"], "model": model}
    a_actions = match.get("a_actions") or {}
    for action in scenario["actions"]:
        verdict = a_actions.get(action["id"], "missing")
        if verdict in ("missing", "conflict"):
            kind = "ours_only" if verdict == "missing" else "conflict"
            rows.append({**base, "kind": kind, "item": action["id"], "ours": action["text"], "independent": ""})
    for wrong in scenario.get("wrong", []):
        if (match.get("a_wrong") or {}).get(wrong["id"]) == "asserted":
            rows.append({**base, "kind": "conflict", "item": wrong["id"], "ours": "틀린 주장: " + wrong["text"], "independent": "(독립 정답지가 이 주장을 함)"})
    for entry in match.get("b_actions") or []:
        index = entry.get("index")
        if not isinstance(index, int) or not 0 <= index < len(independent["actions"]):
            continue
        text = independent["actions"][index]["text"]
        if entry.get("match") == "extra":
            rows.append({**base, "kind": "independent_only", "item": "", "ours": "", "independent": text})
        elif entry.get("match") == "conflict":
            with_id = str(entry.get("with", ""))
            ours = next((i["text"] for i in [*scenario["actions"], *scenario.get("wrong", [])] if i["id"] == with_id), "")
            rows.append({**base, "kind": "conflict", "item": with_id, "ours": ours, "independent": text})
    ours_dates = set(scenario.get("deadlines", []))
    their_dates = {d["date"]: d["what"] for d in independent["deadlines"]}
    for date in sorted(ours_dates - set(their_dates)):
        rows.append({**base, "kind": "deadline", "item": date, "ours": f"기한 {date}", "independent": "(이 날짜 없음)"})
    for date in sorted(set(their_dates) - ours_dates):
        rows.append({**base, "kind": "deadline", "item": date, "ours": "(이 날짜 없음)", "independent": f"{date}: {their_dates[date]}"})
    return rows


KIND_ORDER = {"conflict": 0, "deadline": 1, "ours_only": 2, "independent_only": 3}
KIND_LABEL = {
    "conflict": "서로 반대",
    "deadline": "기한이 다름",
    "ours_only": "우리 정답지에만 있음",
    "independent_only": "독립 정답지에만 있음",
}


def priority_list(rows: list[dict], models: list[str]) -> list[dict]:
    """One row per difference; the same item from several models is one row naming them all.
    independent_only items are per model (their wording differs), so they stay separate."""
    merged: dict[tuple, dict] = {}
    for row in rows:
        key = (row["scenario"], row["kind"], row["item"] or row["independent"])
        if key not in merged:
            merged[key] = {**row, "models": [], "independent": ""}
        entry = merged[key]
        if row["model"] not in entry["models"]:
            entry["models"].append(row["model"])
        said = [part for part in entry["independent"].split(" / ") if part]
        if row["independent"] and row["independent"] not in said:
            # A real sentence from the independent key replaces the placeholder.
            said = [part for part in said if not part.startswith("(")] if not row["independent"].startswith("(") else said
            if not (row["independent"].startswith("(") and said):
                said.append(row["independent"])
        entry["independent"] = " / ".join(said)
    result = sorted(
        merged.values(),
        key=lambda r: (KIND_ORDER[r["kind"]], -len(r["models"]), r["scenario"]),
    )
    return [
        {
            "priority": number,
            "scenario": r["scenario"],
            "difference": KIND_LABEL[r["kind"]],
            "item": r["item"],
            "ours": r["ours"],
            "independent": r["independent"],
            "models": ", ".join(r["models"]),
            "models_agreeing": f"{len(r['models'])}/{len(models)}",
            "message": r["message"],
            "official_check": "",
        }
        for number, r in enumerate(result, start=1)
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scenarios", default="data/eval/case_scenarios.jsonl")
    parser.add_argument("--models", nargs="*", help="Writers of the independent key (default: the chat model, other companies if keys are set).")
    parser.add_argument("--match-model", help="Matches the two keys item by item (default: the chat model).")
    parser.add_argument("--only", nargs="*")
    parser.add_argument("--output-dir", default="data/eval/reports")
    parser.add_argument("--csv", default="data/eval/answer_key_disagreements.csv")
    args = parser.parse_args()

    settings = get_settings()
    args.match_model = args.match_model or settings.chat_model
    wanted, missing_keys = (args.models, []) if args.models else judging.default_judges([settings.chat_model])
    models, missing = judging.usable(wanted)
    missing_keys = list(dict.fromkeys([*missing_keys, *missing]))
    for key_name in missing_keys:
        logging.warning("%s is not in .env: no independent key from that company (add the key to use one).", key_name)
    scenarios = [s for s in load_scenarios(Path(args.scenarios)) if not args.only or s["id"] in args.only]
    cache = JsonCache(settings.processed_dir / "eval_cache" / "independent_key.json")
    match_call = judging.caller(args.match_model)

    def run(job):
        model, scenario = job
        independent = clean_key(cached(cache, model, WRITE_PROMPT, facts_text(scenario), judging.caller(model)))
        match = cached(cache, args.match_model, MATCH_PROMPT, key_text(scenario, independent), match_call) or {}
        logging.info("%s %s: %d actions, %d deadlines", model, scenario["id"], len(independent["actions"]), len(independent["deadlines"]))
        return model, scenario, independent, match

    for model in models:
        judging.caller(model)
    jobs = [(model, scenario) for model in models for scenario in scenarios]
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(run, jobs))
    cache.save()

    rows, cases = [], {}
    for model, scenario, independent, match in results:
        found = differences(scenario, model, independent, match)
        rows += found
        cases.setdefault(scenario["id"], {"id": scenario["id"], "message": scenario["message"], "keys": {}})
        cases[scenario["id"]]["keys"][model] = {"key": independent, "match": match, "differences": len(found)}
    listed = priority_list(rows, models)
    # Verdicts a person already wrote from official sources are kept on a rerun.
    csv_path = Path(args.csv)
    if csv_path.is_file():
        with csv_path.open(encoding="utf-8-sig") as file:
            done = {(r["scenario"], r["difference"], r["item"] or r["independent"]): r.get("official_check", "") for r in csv.DictReader(file)}
        for row in listed:
            row["official_check"] = done.get((row["scenario"], row["difference"], row["item"] or row["independent"]), "")

    totals = {}
    for model in models:
        mine = [r for r in rows if r["model"] == model]
        matches = [(s, m) for name, s, _, m in results if name == model]
        totals[model] = {
            "our_actions": sum(len(s["actions"]) for s, _ in matches),
            "our_actions_covered": sum(
                (m.get("a_actions") or {}).get(a["id"]) == "covered" for s, m in matches for a in s["actions"]
            ),
            "ours_only": sum(r["kind"] == "ours_only" for r in mine),
            "independent_only": sum(r["kind"] == "independent_only" for r in mine),
            "conflict": sum(r["kind"] == "conflict" for r in mine),
            "deadline": sum(r["kind"] == "deadline" for r in mine),
            "scenarios_without_difference": sum(1 for s, _ in matches if not any(r["scenario"] == s["id"] for r in mine)),
        }
    report = {
        "today": TODAY,
        "models": models,
        "match_model": args.match_model,
        "missing_keys": missing_keys,
        "scenarios_file": args.scenarios,
        "summary": {
            "by_model": totals,
            "differences": len(listed),
            "by_kind": {KIND_LABEL[k]: sum(r["difference"] == KIND_LABEL[k] for r in listed) for k in KIND_ORDER},
            "found_by_every_model": sum(r["models_agreeing"] == f"{len(models)}/{len(models)}" for r in listed),
        },
        "differences": listed,
        "cases": list(cases.values()),
    }
    output_path = write_report(report, report_path(args.output_dir, "independent_key"))
    with Path(args.csv).open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=list(listed[0]) if listed else ["priority"])
        writer.writeheader()
        writer.writerows(listed)
    print(json.dumps(report["summary"], ensure_ascii=False, indent=1))
    logging.info("Wrote %s and %s", output_path, args.csv)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    main()
