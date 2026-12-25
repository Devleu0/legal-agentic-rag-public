"""The scripts RF-2 rewired, run end to end on fake clients (no API call): the rows,
reports and costs they write keep their shape."""

import csv
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from claude_fake import message
from legal_agentic_rag import llm
from legal_agentic_rag.eval import klac

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
CASES = [
    {"id": "KLAC-001", "group": "주택임대차", "question": "보증금을 못 받았어요", "klac_answer": "임차권등기명령을 신청하세요."},
    {"id": "KLAC-002", "group": "상속", "question": "상속 포기는 언제까지?", "klac_answer": "안 날부터 3개월입니다."},
]
GRADE_COLUMNS = ["question_id", "group", "question", "ground_truth", "chatbot_response", "status", "evaluation_reasoning",
                 "score", "note", "question_cost_usd", "cumulative_cost_usd"]


def load(name):
    spec = importlib.util.spec_from_file_location(f"script_{name}_run", SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def reply(text, input_tokens=1_000_000, output_tokens=100_000):
    """A Claude reply that used this many tokens (Sonnet: $2.00 + $1.00)."""
    found = message(text)
    found.usage = SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens)
    return found


class FakeKlacClaude:
    """Answers questions, and grades as the judge (JUDGE_SYSTEM) with 4."""

    def __init__(self):
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if kwargs.get("system") == klac.JUDGE_SYSTEM:
            return reply('{"reasoning": "핵심이 같음", "score": 4, "note": ""}')
        return reply("임차권등기명령을 신청할 수 있습니다.")


@pytest.fixture
def klac_files(tmp_path):
    cases = tmp_path / "cases.jsonl"
    cases.write_text("".join(json.dumps(case, ensure_ascii=False) + "\n" for case in CASES), encoding="utf-8")
    ids = tmp_path / "ids.txt"
    ids.write_text("KLAC-001\nKLAC-002\n", encoding="utf-8")
    return cases, ids, tmp_path / "grades" / "out.jsonl"


def test_grade_klac_standalone_writes_the_same_rows(monkeypatch, klac_files, capsys):
    module = load("grade_klac_standalone")
    cases, ids, out = klac_files
    client = FakeKlacClaude()
    monkeypatch.setattr(llm, "make_client", lambda *args, **kwargs: client)
    argv = ["x", "--model", "claude-sonnet-5-5", "--cases", str(cases), "--ids-file", str(ids), "--output", str(out), "--max-usd", "100", "--workers", "1"]
    monkeypatch.setattr(sys, "argv", argv)
    assert module.main() == 0

    rows = klac.read_grades(out)
    assert [list(row) for row in rows] == [[
        "question_id", "group", "question", "ground_truth", "chatbot_response", "status", "model", "effort",
        "evaluation_reasoning", "score", "note", "question_cost_usd", "cumulative_cost_usd", "seconds",
    ]] * 2
    assert [(row["status"], row["score"]) for row in rows] == [("ANSWERED", 4)] * 2
    # Two calls a question (answer, judge), each $3.00 at Sonnet's list price.
    assert [row["question_cost_usd"] for row in rows] == [6.0, 6.0]
    assert [row["cumulative_cost_usd"] for row in rows] == [6.0, 12.0]
    with out.with_suffix(".csv").open(encoding="utf-8-sig", newline="") as file:
        assert next(csv.reader(file)) == GRADE_COLUMNS
    assert "이번 실행 토큰 {'claude_in': 4000000, 'claude_out': 400000, 'web_searches': 0}" in capsys.readouterr().out

    # A rerun resumes: nothing left to do, nothing called.
    client.calls.clear()
    assert module.main() == 0 and client.calls == [] and len(klac.read_grades(out)) == 2


def test_grade_klac_standalone_stops_before_the_cap(monkeypatch, klac_files):
    module = load("grade_klac_standalone")
    cases, ids, out = klac_files
    monkeypatch.setattr(llm, "make_client", lambda *args, **kwargs: FakeKlacClaude())
    # The first question costs $6.00; the second would pass $10 (6.00 + 6.00 x 1 worker).
    argv = ["x", "--model", "claude-sonnet-5-5", "--cases", str(cases), "--ids-file", str(ids), "--output", str(out), "--max-usd", "10", "--workers", "1"]
    monkeypatch.setattr(sys, "argv", argv)
    module.main()
    assert [row["question_id"] for row in klac.read_grades(out)] == ["KLAC-001"]


class FakeOrchestrator:
    """The service: embeds the question (OpenAI), then answers."""

    def __init__(self, embedder):
        self.embedder = embedder

    def query(self, question):
        self.embedder.embeddings.create(model="text-embedding-3-small", input=[question])
        return {
            "status": "ANSWERED",
            "answer": "임차권등기명령을 신청할 수 있습니다.",
            "trust_score": 0.7,
            "interpretation": {"query": question},
            "trust": {"reason_codes": [{"code": "verified"}]},
            "citations": [{"document_title": "주택임대차보호법", "article_number": "제3조의3", "verified": True, "cited_in_answer": True}],
            "trajectory": [],
            "timings": {},
        }


def test_grade_klac_writes_the_same_rows_and_prices_embeddings(monkeypatch, klac_files):
    module = load("grade_klac")
    cases, _, out = klac_files
    client = FakeKlacClaude()
    monkeypatch.setattr(llm, "make_client", lambda *args, **kwargs: client)
    embedder = SimpleNamespace(embeddings=SimpleNamespace(create=lambda **kwargs: SimpleNamespace(usage=SimpleNamespace(prompt_tokens=1_000_000))))
    monkeypatch.setattr(module, "OpenAI", lambda **kwargs: embedder)

    def build(settings, claude, embedder_given):
        assert claude is client and embedder_given is embedder
        return FakeOrchestrator(embedder_given)

    monkeypatch.setattr(module, "build_orchestrator", build)
    monkeypatch.setattr(sys, "argv", ["x", "--cases", str(cases), "--output", str(out), "--max-usd", "100", "--stop-usd", "90"])
    assert module.main() == 0

    rows = klac.read_grades(out)
    assert [list(row) for row in rows] == [[
        "question_id", "group", "question", "ground_truth", "chatbot_response", "status", "trust_score",
        "evaluation_reasoning", "score", "note", "question_cost_usd", "cumulative_cost_usd", "seconds",
        "interpretation", "reason_codes", "sources", "trajectory", "timings",
    ]] * 2
    # The judge's $3.00 and one embedding call of 1M tokens at $0.02.
    assert [row["question_cost_usd"] for row in rows] == [3.02, 3.02]
    with out.with_suffix(".csv").open(encoding="utf-8-sig", newline="") as file:
        assert next(csv.reader(file)) == GRADE_COLUMNS


def test_evaluate_contract_report_keeps_its_shape(monkeypatch, tmp_path, capsys):
    module = load("evaluate_contract")
    item = {"id": "KC-01", "note": "테스트", "text": "제1조 보증금은 1억 원으로 한다.\n제2조 임대인의 수선의무는 면제한다.", "expected": [{"rule": "all_repairs_tenant", "contains": "수선의무"}]}
    eval_set = tmp_path / "set.jsonl"
    eval_set.write_text(json.dumps(item, ensure_ascii=False) + "\n", encoding="utf-8")
    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=lambda **kwargs: reply('{"findings": []}', 10_000, 1_000))))
    monkeypatch.setattr(llm, "make_client", lambda *args, **kwargs: client)
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["x", "--eval-set", str(eval_set), "--runs", "2", "--output-dir", str(tmp_path / "reports")])
    module.main()

    [path] = (tmp_path / "reports").glob("contract_*.json")
    report = json.loads(path.read_text(encoding="utf-8"))
    assert list(report) == ["created_at", "eval_set", "model", "runs", "summary", "per_rule", "results"]
    assert list(report["summary"]) == [
        "contracts_checked", "expected_findings", "found", "missed", "false_findings", "false_by_rule",
        "clean_contracts", "clean_contracts_with_a_finding", "input_tokens", "output_tokens",
        "estimated_cost_krw", "stopped_at_cost_cap",
    ]
    # Two checks of 10,000 in and 1,000 out at Sonnet's (2.00, 10.00): 2 x $0.03 x 1,400 won.
    assert (report["summary"]["input_tokens"], report["summary"]["output_tokens"], report["summary"]["estimated_cost_krw"]) == (20_000, 2_000, 84)
    assert report["summary"]["missed"] == 2 and not report["summary"]["stopped_at_cost_cap"]
    out = capsys.readouterr().out
    assert out.endswith(f"report: {path.relative_to(tmp_path)}\n") and '"estimated_cost_krw": 84' in out


def test_evaluate_contract_stops_between_contracts_and_still_reports(monkeypatch, tmp_path):
    module = load("evaluate_contract")
    item = {"id": "KC-02", "note": "", "text": "제1조 임대차기간은 1년으로 한다.", "expected": []}
    eval_set = tmp_path / "set.jsonl"
    eval_set.write_text(json.dumps(item, ensure_ascii=False) + "\n", encoding="utf-8")
    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=lambda **kwargs: reply('{"findings": []}', 10_000, 1_000))))
    monkeypatch.setattr(llm, "make_client", lambda *args, **kwargs: client)
    monkeypatch.setattr(module, "ROOT", tmp_path)
    # 42 won a check: the third check would start above 80 won, so the run stops after two.
    monkeypatch.setattr(sys, "argv", ["x", "--eval-set", str(eval_set), "--runs", "5", "--max-cost-krw", "80", "--output-dir", str(tmp_path)])
    module.main()
    [path] = tmp_path.glob("contract_*.json")
    summary = json.loads(path.read_text(encoding="utf-8"))["summary"]
    assert (summary["contracts_checked"], summary["stopped_at_cost_cap"], summary["estimated_cost_krw"]) == (2, True, 84)
