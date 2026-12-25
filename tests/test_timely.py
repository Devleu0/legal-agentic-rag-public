from types import SimpleNamespace

import pytest

from legal_agentic_rag import config, llm, timely


def completion(content=None, tool_calls=None, finish_reason="stop"):
    message = SimpleNamespace(content=content, tool_calls=tool_calls)
    return SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason=finish_reason)],
        model="gpt-5.5",
        usage=SimpleNamespace(prompt_tokens=11, completion_tokens=7),
    )


class FakeCalls:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    def create(self, **params):
        self.calls.append(params)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    generate_content = create


def fake_client(route_name, *replies):
    calls = FakeCalls(replies)
    client = timely.TimelyClient("tgpt_sk_test")
    if route_name == "anthropic":
        sdk = SimpleNamespace(messages=calls)
    elif route_name == "google":
        sdk = SimpleNamespace(models=calls)
    else:
        sdk = SimpleNamespace(chat=SimpleNamespace(completions=calls))
    client._sdks[route_name] = sdk
    return client, calls


def bad_request(module):
    import httpx

    request = httpx.Request("POST", "https://x")
    return module.BadRequestError("rejected", response=httpx.Response(400, request=request), body=None)


def test_routes_follow_the_official_model_names():
    assert timely.route("claude-sonnet-5-5") == "anthropic"
    assert timely.route("gemini-3.5-flash") == "google"
    assert timely.route("gpt-5.5") == timely.route("o3") == "openai"
    assert timely.route("solar-pro4") == "upstage"
    for retired in ("anthropic/claude-sonnet-5", "grok-4", "gpt-5.5-pro", "gpt-5.3-codex"):
        with pytest.raises(ValueError):
            timely.route(retired)


def test_base_urls_are_per_company_and_ignore_the_old_bridge(monkeypatch):
    monkeypatch.delenv("TIMELYGPT_BASE_URL", raising=False)
    assert timely.base_url("anthropic") == "https://hello.timelyai.io/api/v2/chat/direct/anthropic"
    assert timely.base_url("google") == "https://hello.timelyai.io/api/v2/chat/direct/google"
    assert timely.base_url("openai") == "https://hello.timelyai.io/api/v2/chat/direct/openai/v1"
    assert timely.base_url("upstage") == "https://hello.timelyai.io/api/v2/chat/direct/upstage/v1"
    monkeypatch.setenv("TIMELYGPT_BASE_URL", "https://hello.timelygpt.co.kr/api/v2/chat/bridge/openai")
    assert timely.direct_root() == timely.DIRECT_ROOT


def test_claude_goes_through_the_anthropic_sdk_without_the_fallback_beta():
    reply = SimpleNamespace(content=[SimpleNamespace(type="text", text="서울")], stop_reason="end_turn")
    client, calls = fake_client("anthropic", reply)
    message = llm.create(client, "claude-sonnet-5-5", [{"role": "user", "content": "수도?"}], system="짧게", effort="high")
    assert llm.text_of(message) == "서울"
    sent = calls.calls[0]
    assert sent["system"] == "짧게" and sent["output_config"] == {"effort": "high"}
    assert "betas" not in sent and "fallbacks" not in sent


def test_claude_web_search_dropped_when_rejected():
    import anthropic

    reply = SimpleNamespace(content=[SimpleNamespace(type="text", text="ok")], stop_reason="end_turn")
    client, calls = fake_client("anthropic", bad_request(anthropic), reply)
    message = llm.create(client, "claude-sonnet-5-5", [{"role": "user", "content": "q"}], tools=[llm.WEB_SEARCH_TOOL])
    assert llm.text_of(message) == "ok"
    assert calls.calls[0]["tools"] == [llm.WEB_SEARCH_TOOL] and "tools" not in calls.calls[1]


def test_gpt_reply_reads_like_an_anthropic_message():
    client, calls = fake_client("openai", completion("서울"))
    message = llm.create(client, "gpt-5.5", [{"role": "user", "content": "수도?"}], system="짧게", effort="xhigh")
    assert llm.text_of(message) == "서울"
    assert message.stop_reason == "end_turn" and message.usage.input_tokens == 11
    sent = calls.calls[0]
    assert sent["messages"][0] == {"role": "system", "content": "짧게"}
    assert sent["reasoning_effort"] == "high" and sent["max_completion_tokens"] == llm.MAX_TOKENS
    assert "betas" not in sent and "fallbacks" not in sent


def test_solar_keeps_max_tokens_and_skips_effort():
    client, calls = fake_client("upstage", completion("네"))
    llm.create(client, "solar-pro4", [{"role": "user", "content": "q"}], effort="low", max_tokens=64)
    assert calls.calls[0]["max_tokens"] == 64 and "reasoning_effort" not in calls.calls[0]


def test_chat_tool_round_trip_translates_both_ways():
    call = SimpleNamespace(id="c1", function=SimpleNamespace(name="get_article", arguments='{"name": "제3조"}'))
    client, calls = fake_client("openai", completion(None, [call], "tool_calls"), completion("끝"))
    tools = [{"name": "get_article", "description": "d", "input_schema": {"type": "object"}}]
    messages = [{"role": "user", "content": "가져와"}]
    first = llm.create(client, "gpt-5.5", messages, tools=tools)
    assert first.stop_reason == "tool_use"
    (block,) = first.content
    assert (block.type, block.name, block.input) == ("tool_use", "get_article", {"name": "제3조"})
    assert calls.calls[0]["tools"][0]["function"]["parameters"] == {"type": "object"}

    messages += [
        {"role": "assistant", "content": first.content},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "c1", "content": "본문"}]},
    ]
    llm.create(client, "gpt-5.5", messages, tools=tools)
    sent = calls.calls[1]["messages"]
    assert sent[1]["tool_calls"][0]["id"] == "c1"
    assert sent[2] == {"role": "tool", "tool_call_id": "c1", "content": "본문"}


def test_content_filter_is_a_refusal():
    client, _ = fake_client("openai", completion("", finish_reason="content_filter"))
    with pytest.raises(llm.Refused):
        llm.text_of(llm.create(client, "gpt-5.5", [{"role": "user", "content": "q"}]))


def gemini_response(parts, finish="STOP"):
    return SimpleNamespace(
        candidates=[SimpleNamespace(content=SimpleNamespace(parts=parts), finish_reason=SimpleNamespace(name=finish))],
        usage_metadata=SimpleNamespace(prompt_token_count=5, candidates_token_count=3),
    )


def test_gemini_tool_round_trip_translates_both_ways():
    call = SimpleNamespace(function_call=SimpleNamespace(id="g1", name="get_article", args={"name": "제3조"}), text=None)
    client, calls = fake_client("google", gemini_response([call]), gemini_response([SimpleNamespace(function_call=None, text="끝", thought=False)]))
    tools = [{"name": "get_article", "description": "d", "input_schema": {"type": "object"}}]
    messages = [{"role": "user", "content": "가져와"}]
    first = llm.create(client, "gemini-3.5-flash", messages, system="짧게", tools=tools, effort="max")
    assert first.stop_reason == "tool_use" and first.usage.output_tokens == 3
    config_sent = calls.calls[0]["config"]
    assert config_sent["system_instruction"] == "짧게"
    assert config_sent["tools"][0]["function_declarations"][0]["parameters_json_schema"] == {"type": "object"}
    assert config_sent["thinking_config"] == {"thinking_level": "high"}

    messages += [
        {"role": "assistant", "content": first.content},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "g1", "content": "본문"}]},
    ]
    second = llm.create(client, "gemini-3.5-flash", messages, tools=tools)
    assert llm.text_of(second) == "끝"
    contents = calls.calls[1]["contents"]
    assert contents[1] == {"role": "model", "parts": [{"function_call": {"id": "g1", "name": "get_article", "args": {"name": "제3조"}}}]}
    assert contents[2]["parts"][0]["function_response"] == {"id": "g1", "name": "get_article", "response": {"result": "본문"}}


def test_gemini_web_search_is_google_search_and_safety_is_a_refusal():
    client, calls = fake_client("google", gemini_response([], finish="SAFETY"))
    message = llm.create(client, "gemini-3.5-flash", [{"role": "user", "content": "q"}], tools=[llm.WEB_SEARCH_TOOL])
    assert calls.calls[0]["config"]["tools"] == [{"google_search": {}}]
    with pytest.raises(llm.Refused):
        llm.text_of(message)


def test_settings_and_key_follow_the_provider(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "timely")
    # Timely is used only when there is no Anthropic key.
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("TIMELYGPT_API_KEY", raising=False)
    monkeypatch.delenv("TIMELY_API_KEY", raising=False)
    monkeypatch.delenv("TIMELY_CHAT_MODEL", raising=False)
    assert config.get_settings().chat_model == "claude-sonnet-5-5"
    assert not llm.has_key() and llm.key_variable() == "TIMELYGPT_API_KEY"
    monkeypatch.setenv("TIMELYGPT_API_KEY", "tgpt_sk_test")
    assert llm.has_key()
    assert isinstance(llm.make_client(), timely.TimelyClient)
    monkeypatch.setenv("TIMELY_CHAT_MODEL", "gemini-3.5-flash")
    assert config.get_settings().chat_model == "gemini-3.5-flash"
    monkeypatch.setenv("TIMELY_CHAT_MODEL", "anthropic/claude-sonnet-5")
    with pytest.raises(ValueError):
        config.get_settings()


def test_anthropic_comes_first_when_its_key_is_set(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "timely")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.delenv("TIMELYGPT_API_KEY", raising=False)
    monkeypatch.delenv("CHAT_MODEL", raising=False)
    assert llm.provider() == "anthropic"
    assert llm.key_variable() == "ANTHROPIC_API_KEY" and llm.has_key()
    assert config.get_settings().chat_model == "claude-sonnet-5-5"
    assert not isinstance(llm.make_client(), timely.TimelyClient)
