import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from legal_agentic_rag import config, llm, timely
from legal_agentic_rag.eval.cost import CostCap


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, Path("scripts") / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_client_for_routes_by_model_name(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setenv("TIMELYGPT_API_KEY", "tgpt_sk_test")
    assert not isinstance(llm.client_for("claude-sonnet-5-5"), timely.TimelyClient)
    assert isinstance(llm.client_for("gpt-6.2-sol"), timely.TimelyClient)
    assert isinstance(llm.client_for("gemini-4-neon"), timely.TimelyClient)
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    assert isinstance(llm.client_for("claude-sonnet-5-5"), timely.TimelyClient)
    with pytest.raises(ValueError):
        llm.client_for("grok-5")


def test_with_model_sets_every_text_role(monkeypatch):
    monkeypatch.setenv("ANSWER_MODEL", "claude-opus-5-5")
    settings = config.with_model(config.get_settings(), "gpt-6.2-sol")
    assert settings.chat_model == settings.answer_model_name == settings.verify_model_name == "gpt-6.2-sol"


def test_gemini_thinking_tokens_count_as_output():
    response = SimpleNamespace(
        candidates=[SimpleNamespace(content=SimpleNamespace(parts=[SimpleNamespace(function_call=None, text="네", thought=False)]), finish_reason=SimpleNamespace(name="STOP"))],
        usage_metadata=SimpleNamespace(prompt_token_count=10, candidates_token_count=5, thoughts_token_count=40),
    )
    assert timely.gemini_message(response, "gemini-4-neon").usage.output_tokens == 45


def test_cost_cap_prices_new_models_and_stops():
    class Messages:
        def create(self, **kwargs):
            return SimpleNamespace(usage=SimpleNamespace(input_tokens=1_000_000, output_tokens=0))

    client = SimpleNamespace(beta=SimpleNamespace(messages=Messages()))
    cap = CostCap(client, None, max_krw=1000)
    client.beta.messages.create(model="gpt-6.2-sol")
    assert round(cap.krw) == 2800
    with pytest.raises(SystemExit):
        client.beta.messages.create(model="gpt-6.2-sol")


def test_claim_check_fills_missing_verdicts_and_summarizes(monkeypatch):
    regrade = load_script("regrade_claims")
    replies = iter(['{"verdicts": [{"n": 1, "verdict": "correct", "source": 1}, {"n": 2, "verdict": "unverifiable", "missing_source": true}]}'])
    monkeypatch.setattr(regrade.llm, "ask", lambda *a, **k: next(replies))

    class NoCache:
        def get(self, key):
            return None

        def put(self, key, value):
            pass

    rows = regrade.check(None, "solar-mini4", "q", "[근거 1] ...", ["a", "b", "c"], NoCache())
    assert [r["verdict"] for r in rows] == ["correct", "unverifiable", "unverifiable"]
    assert rows[1]["missing_source"] and rows[2]["reason"] == "판정 누락"
    summary = regrade.summarize([{"withheld": False, "claims": rows}, {"withheld": True, "claims": None}, {"withheld": False, "claims": None}])
    assert (summary["claims"], summary["correct"], summary["withheld"], summary["failed"], summary["missing_sources"]) == (3, 1, 1, 1, 1)
    assert summary["upper_bound_if_all_unverifiable_are_correct"] == "3/3 (100.0%)"
