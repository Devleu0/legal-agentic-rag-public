import csv
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from claude_fake import FakeClaude
from legal_agentic_rag.eval import klac
from legal_agentic_rag.eval.cost import UsdMeter

CASE = {"id": "KLAC-001", "question": "보증금을 못 받았어요", "klac_answer": "임차권등기명령을 신청할 수 있습니다."}
SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def test_the_rubric_did_not_change_in_the_move():
    # sha256 of scripts/grade_klac.py's JUDGE_SYSTEM at b9b9d72; runs stay comparable (D-52).
    assert hashlib.sha256(klac.JUDGE_SYSTEM.encode()).hexdigest() == "7f89ad425f57e1d723ecc3e7321c3cb02b8fe59ca2bab4660958a3bd4792c9b8"


def test_judge_reads_the_score_and_asks_again_after_broken_json():
    replies = iter(['{"reasoning": "근거가 "틀림"", "score": 2}', '```json\n{"reasoning": "맞음", "score": 5, "note": " "}\n```'])
    client = FakeClaude(other=lambda kwargs: next(replies))
    grade = klac.judge(client, "claude-sonnet-5-5", CASE, "답변")
    assert grade == {"reasoning": "맞음", "score": 5, "note": ""}
    assert len(client.calls) == 2
    first = client.calls[0]
    assert first["system"] == klac.JUDGE_SYSTEM and first["output_config"] == {"effort": "low"}
    assert "[모범답안(법률구조공단)]\n임차권등기명령을" in first["messages"][0]["content"]


def test_judge_rejects_a_score_off_the_rubric():
    with pytest.raises(ValueError, match="out of range"):
        klac.judge(FakeClaude(other='{"reasoning": "", "score": 7}'), "claude-sonnet-5-5", CASE, "답변")


def test_grade_file_appends_rows_and_reads_them_back(tmp_path):
    path = tmp_path / "grades.jsonl"
    assert klac.read_grades(path) == []
    rows = [{"question_id": "KLAC-001", "score": 4, "note": ""}, {"question_id": "KLAC-002", "score": None, "note": "보류"}]
    for row in rows:
        klac.append_grade(path, row)
    # The text grade_klac.py wrote before: one json.dumps(ensure_ascii=False) line per row.
    assert path.read_text(encoding="utf-8") == "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    assert klac.read_grades(path) == rows


def test_csv_keeps_its_columns(tmp_path):
    path = tmp_path / "grades.csv"
    klac.write_csv([{"question_id": "KLAC-001", "score": 4, "extra": "not a column"}], path)
    with path.open(encoding="utf-8-sig", newline="") as file:
        assert next(csv.reader(file)) == [
            "question_id", "group", "question", "ground_truth", "chatbot_response", "status",
            "evaluation_reasoning", "score", "note", "question_cost_usd", "cumulative_cost_usd",
        ]


def test_summary_and_comparison(capsys):
    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=lambda **kwargs: None)))
    meter = UsdMeter(client)
    rows = [
        {"question_id": "A", "score": 5, "note": "", "cumulative_cost_usd": 0.1},
        {"question_id": "B", "score": None, "note": "보류", "cumulative_cost_usd": 0.2},
        {"question_id": "C", "score": 1, "note": "", "cumulative_cost_usd": 0.3},
    ]
    klac.summarize(rows, 4, "한도", meter)
    out = capsys.readouterr().out
    assert "진행 3/4 (75%), 채점 2, 보류 1, 오류 0" in out and "평균 점수 3.00" in out
    assert "이번 실행 토큰 {'claude_in': 0, 'claude_out': 0, 'web_searches': 0}" in out and "중단: 한도" in out

    earlier = {"A": {"question_id": "A", "score": 3, "note": ""}, "C": {"question_id": "C", "score": None, "note": "보류"}}
    klac.compare(earlier, rows)
    out = capsys.readouterr().out
    assert "3 → 5: 1" in out and "보류 → 1: 1" in out and "새로 답했지만 1점: C" in out


def test_scripts_import_the_package_not_each_other():
    """The package is installed in editable mode: no script edits sys.path, and none imports
    another script (grade_klac_standalone.py used to import grade_klac.py)."""
    names = {path.stem for path in SCRIPTS.glob("*.py")}
    for path in SCRIPTS.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "sys.path" not in text, path.name
        for name in names:
            assert f"from {name} import" not in text and f"import {name}\n" not in text, (path.name, name)
