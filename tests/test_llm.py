import pytest

from claude_fake import FakeClaude, message
from legal_agentic_rag import config, llm


def test_every_call_goes_to_claude_with_the_refusal_fallback():
    client = FakeClaude(answer="답", other="{}")

    assert llm.ask(client, "claude-sonnet-5-5", "질문", effort="medium") == "답"
    sent = client.calls[0]
    assert sent["model"] == "claude-sonnet-5-5"
    assert sent["messages"] == [{"role": "user", "content": "질문"}]
    assert sent["betas"] == [llm.FALLBACK_BETA] and sent["fallbacks"] == "default"
    assert sent["output_config"] == {"effort": "medium"}
    assert "system" not in sent and "tools" not in sent and "temperature" not in sent


def test_a_refusal_from_both_models_raises():
    client = FakeClaude(answer=lambda kwargs: message("", stop_reason="refusal"))
    with pytest.raises(llm.Refused):
        llm.ask(client, "claude-sonnet-5-5", "질문")


def test_only_the_text_blocks_are_the_reply():
    from types import SimpleNamespace

    reply = SimpleNamespace(
        stop_reason="end_turn",
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=" 「민법」 제750조 ")],
    )
    assert llm.text_of(reply) == "「민법」 제750조"


def test_json_is_cut_out_of_a_fence_or_a_sentence():
    assert llm.json_text('```json\n{"a": 1}\n```') == '{"a": 1}'
    assert llm.json_text('결과입니다: {"a": [1, 2]} 끝') == '{"a": [1, 2]}'
    assert llm.json_text('{"a": 1}') == '{"a": 1}'
    assert llm.json_text("JSON 아님") == "JSON 아님"


def test_settings_default_to_claude_sonnet_and_refuse_gpt(monkeypatch):
    for name in ("CHAT_MODEL", "ANSWER_MODEL", "VERIFY_MODEL", "ANSWER_EFFORT", *config.LEGACY_MODEL_VARIABLES):
        monkeypatch.delenv(name, raising=False)
    settings = config.get_settings()
    assert settings.chat_model == "claude-sonnet-5-5"
    assert settings.answer_model_name == settings.verify_model_name == "claude-sonnet-5-5"
    assert settings.answer_effort == "medium"

    monkeypatch.setenv("ANSWER_MODEL", "gpt-4.1")
    with pytest.raises(ValueError, match="Claude"):
        config.get_settings()


def test_old_openai_model_settings_are_ignored_with_a_warning(monkeypatch, caplog):
    for name in ("CHAT_MODEL", "ANSWER_MODEL", "VERIFY_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENAI_ANSWER_MODEL", "gpt-4.1")
    with caplog.at_level("WARNING"):
        settings = config.get_settings()
    assert settings.answer_model_name == "claude-sonnet-5-5"
    assert "OPENAI_ANSWER_MODEL no longer read" in caplog.text


def test_make_client_sends_workspace_header(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_WORKSPACE_ID", "wrkspc_test")
    client = llm.make_client("sk-ant-test")
    assert client.default_headers.get("anthropic-workspace-id") == "wrkspc_test"


def test_make_client_without_workspace(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_WORKSPACE_ID", raising=False)
    client = llm.make_client("sk-ant-test")
    assert "anthropic-workspace-id" not in client.default_headers
