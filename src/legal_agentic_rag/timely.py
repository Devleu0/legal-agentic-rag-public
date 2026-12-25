"""Timely GPT as a stand-in for the Anthropic client (LLM_PROVIDER=timely).

From 2026-11-18 Timely serves each company's models at that company's own address
(timely-gpt-sdk, DIRECT_API_GUIDE.md), with the same tgpt_sk_ key everywhere:

    Anthropic  {DIRECT_ROOT}/anthropic      Anthropic SDK (x-api-key)
    Google     {DIRECT_ROOT}/google         Google Gen AI SDK (x-goog-api-key)
    OpenAI     {DIRECT_ROOT}/openai/v1      OpenAI SDK, Chat Completions
    Upstage    {DIRECT_ROOT}/upstage/v1     OpenAI SDK, Chat Completions

Model names are the companies' official names with no "company/" prefix
(claude-sonnet-5-5, gemini-3.5-flash, gpt-5.5, solar-pro4); the old OpenAI-compatible
bridge (.../chat/bridge/openai with "anthropic/claude-sonnet-5") is being retired and
answers 410 endpoint_retired once it is. xAI's Grok is no longer served.

Every text call in the project goes through llm.create -> client.beta.messages.create
and reads an Anthropic-shaped reply (content blocks, stop_reason, usage). TimelyClient
offers that same `beta.messages.create` and picks the route from the model name:

- Claude: the Anthropic SDK itself, so the reply is a real Anthropic message. The
  refusal-fallback beta (betas, fallbacks) is Anthropic's own and is not sent; if
  Timely rejects the web search server tool, the call is made again without it.
- Gemini: system, text, tool_use and tool_result blocks -> Gen AI contents and
  function calls; effort -> thinking level; web search -> Google Search grounding
  (only when no function tools are given: Gemini does not mix the two).
- GPT and Solar: Chat Completions messages and tool_calls; effort -> reasoning_effort
  (GPT only); the web search tool has no Chat Completions counterpart and is dropped.
  gpt-5.5-pro and gpt-5.3-codex are Responses-API-only and are refused.

Thinking blocks are dropped on the Gemini and Chat Completions routes.
"""

import json
import logging
import os
import threading
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

DIRECT_ROOT = "https://hello.timelyai.io/api/v2/chat/direct"
DEFAULT_MODEL = "claude-sonnet-5-5"
KEY_VARIABLES = ("TIMELYGPT_API_KEY", "TIMELY_API_KEY")
# Model name prefix -> route. Order matters only for readability; prefixes do not overlap.
ROUTES = {"claude-": "anthropic", "gemini-": "google", "gpt-": "openai", "o3": "openai", "solar-": "upstage"}
RESPONSES_ONLY = {"gpt-5.5-pro", "gpt-5.3-codex"}
STOP_REASONS = {"stop": "end_turn", "tool_calls": "tool_use", "length": "max_tokens", "content_filter": "refusal"}
GEMINI_STOPS = {"STOP": "end_turn", "MAX_TOKENS": "max_tokens", "SAFETY": "refusal", "PROHIBITED_CONTENT": "refusal", "BLOCKLIST": "refusal", "SPII": "refusal"}
# Timely allows 60 requests a minute per key; the SDKs back off and retry on 429.
MAX_RETRIES = 8
EFFORTS = {"low": "low", "medium": "medium", "high": "high", "xhigh": "high", "max": "high"}


def api_key() -> str | None:
    for name in KEY_VARIABLES:
        value = (os.getenv(name) or "").strip()
        if value:
            return value
    return None


def direct_root() -> str:
    """TIMELYGPT_BASE_URL overrides the root; an old bridge address there is ignored."""
    value = (os.getenv("TIMELYGPT_BASE_URL") or "").strip().rstrip("/")
    if "/bridge" in value:
        logger.warning("TIMELYGPT_BASE_URL points at the retired Timely bridge (%s); using %s", value, DIRECT_ROOT)
        return DIRECT_ROOT
    return value or DIRECT_ROOT


def base_url(route_name: str) -> str:
    root = direct_root()
    return {"anthropic": f"{root}/anthropic", "google": f"{root}/google", "openai": f"{root}/openai/v1", "upstage": f"{root}/upstage/v1"}[route_name]


def route(model: str) -> str:
    """"anthropic", "google", "openai" or "upstage" for a Timely model name."""
    if "/" in model:
        raise ValueError(
            f"{model!r}: Timely model names no longer carry a company prefix since 2026-11-18; "
            f"use {model.split('/', 1)[1]!r}-style official names (claude-sonnet-5-5, gemini-3.5-flash, gpt-5.5, solar-pro4)"
        )
    if model in RESPONSES_ONLY:
        raise ValueError(f"{model!r} is served only through the Responses API, which this project does not call")
    for prefix, name in ROUTES.items():
        if model.startswith(prefix):
            return name
    raise ValueError(f"{model!r} is not a Timely model (Claude, Gemini, GPT or Solar; Grok is no longer served)")


@dataclass
class TextBlock:
    text: str
    type: str = "text"


@dataclass
class ToolUseBlock:
    id: str
    name: str
    input: dict[str, Any]
    type: str = "tool_use"
    # Gemini 3 refuses the next turn unless its function call comes back with the signature it came with.
    signature: bytes | None = None


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class Message:
    content: list[Any]
    model: str
    stop_reason: str
    usage: Usage = field(default_factory=Usage)
    role: str = "assistant"
    type: str = "message"
    stop_details: Any = None


def _get(block: Any, name: str, default: Any = None) -> Any:
    return block.get(name, default) if isinstance(block, dict) else getattr(block, name, default)


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    return "".join(_get(block, "text", "") or "" for block in content or [] if _get(block, "type") == "text")


def _result_text(block: Any) -> str:
    result = _get(block, "content", "")
    return result if isinstance(result, str) else _text(result)


def _is_web_search(tool: dict[str, Any]) -> bool:
    return str(tool.get("type", "")).startswith("web_search")


# --- Chat Completions (GPT, Solar) ---------------------------------------------------


def to_chat_messages(messages: list[dict[str, Any]], system: str | None) -> list[dict[str, Any]]:
    """Anthropic Messages -> Chat Completions messages."""
    out: list[dict[str, Any]] = [{"role": "system", "content": system}] if system else []
    for message in messages:
        role, content = message["role"], message["content"]
        if isinstance(content, str):
            out.append({"role": role, "content": content})
            continue
        if role == "assistant":
            calls = [
                {
                    "id": _get(block, "id"),
                    "type": "function",
                    "function": {"name": _get(block, "name"), "arguments": json.dumps(_get(block, "input") or {}, ensure_ascii=False)},
                }
                for block in content
                if _get(block, "type") == "tool_use"
            ]
            entry: dict[str, Any] = {"role": "assistant", "content": _text(content) or None}
            if calls:
                entry["tool_calls"] = calls
            out.append(entry)
            continue
        # A user turn: tool results become tool messages, the rest one user message.
        for block in content:
            if _get(block, "type") == "tool_result":
                out.append({"role": "tool", "tool_call_id": _get(block, "tool_use_id"), "content": _result_text(block)})
        text = _text(content)
        if text:
            out.append({"role": "user", "content": text})
    return out


def to_chat_tools(tools: list[dict[str, Any]] | None) -> tuple[list[dict[str, Any]], bool]:
    """Function tools, and whether the web search server tool was asked for."""
    functions, web = [], False
    for tool in tools or []:
        if _is_web_search(tool):
            web = True
        elif "input_schema" in tool:
            functions.append(
                {
                    "type": "function",
                    "function": {"name": tool["name"], "description": tool.get("description", ""), "parameters": tool["input_schema"]},
                }
            )
    return functions, web


def to_message(completion: Any, model: str) -> Message:
    choice = completion.choices[0]
    blocks: list[Any] = []
    if choice.message.content:
        blocks.append(TextBlock(choice.message.content))
    for call in choice.message.tool_calls or []:
        try:
            arguments = json.loads(call.function.arguments or "{}")
        except json.JSONDecodeError:
            arguments = {}
        blocks.append(ToolUseBlock(call.id, call.function.name, arguments if isinstance(arguments, dict) else {}))
    stop = STOP_REASONS.get(choice.finish_reason or "stop", "end_turn")
    if stop == "end_turn" and any(isinstance(block, ToolUseBlock) for block in blocks):
        stop = "tool_use"
    usage = getattr(completion, "usage", None)
    return Message(
        content=blocks,
        model=getattr(completion, "model", None) or model,
        stop_reason=stop,
        usage=Usage(getattr(usage, "prompt_tokens", 0) or 0, getattr(usage, "completion_tokens", 0) or 0),
    )


def chat_create(client: Any, route_name: str, model: str, messages, max_tokens, system, tools, effort) -> Message:
    import openai

    params: dict[str, Any] = {"model": model, "messages": to_chat_messages(messages, system)}
    # GPT-5 and the o-series take max_completion_tokens; Solar keeps max_tokens.
    params["max_completion_tokens" if route_name == "openai" else "max_tokens"] = max_tokens
    functions, web = to_chat_tools(tools)
    if functions:
        params["tools"] = functions
    if web:
        logger.warning("web search is not available for %s through Timely; calling without it", model)
    if not (effort and route_name == "openai"):
        return to_message(client.chat.completions.create(**params), model)
    try:
        completion = client.chat.completions.create(**params, reasoning_effort=EFFORTS.get(effort, "medium"))
    except openai.BadRequestError:
        logger.warning("Timely rejected reasoning_effort for %s; calling again without it", model)
        completion = client.chat.completions.create(**params)
    return to_message(completion, model)


# --- Google Gen AI (Gemini) ------------------------------------------------------------


def to_gemini_contents(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Anthropic Messages -> Gen AI contents (role user/model, parts)."""
    names: dict[str, str] = {}  # tool_use id -> function name, for the results that follow
    contents: list[dict[str, Any]] = []
    for message in messages:
        role, content = message["role"], message["content"]
        gemini_role = "model" if role == "assistant" else "user"
        if isinstance(content, str):
            contents.append({"role": gemini_role, "parts": [{"text": content}]})
            continue
        parts: list[dict[str, Any]] = []
        for block in content:
            kind = _get(block, "type")
            if kind == "text" and _get(block, "text"):
                parts.append({"text": _get(block, "text")})
            elif kind == "tool_use":
                names[_get(block, "id")] = _get(block, "name")
                part: dict[str, Any] = {"function_call": {"id": _get(block, "id"), "name": _get(block, "name"), "args": _get(block, "input") or {}}}
                if _get(block, "signature"):
                    part["thought_signature"] = _get(block, "signature")
                parts.append(part)
            elif kind == "tool_result":
                call_id = _get(block, "tool_use_id")
                parts.append({"function_response": {"id": call_id, "name": names.get(call_id, ""), "response": {"result": _result_text(block)}}})
        if parts:
            contents.append({"role": gemini_role, "parts": parts})
    return contents


def gemini_config(max_tokens: int, system: str | None, tools, effort: str | None) -> dict[str, Any]:
    config: dict[str, Any] = {"max_output_tokens": max_tokens}
    if system:
        config["system_instruction"] = system
    functions = [
        {"name": tool["name"], "description": tool.get("description", ""), "parameters_json_schema": tool["input_schema"]}
        for tool in tools or []
        if "input_schema" in tool
    ]
    if functions:
        config["tools"] = [{"function_declarations": functions}]
        config["automatic_function_calling"] = {"disable": True}
    elif any(_is_web_search(tool) for tool in tools or []):
        config["tools"] = [{"google_search": {}}]
    if effort:
        config["thinking_config"] = {"thinking_level": EFFORTS.get(effort, "medium")}
    return config


def gemini_message(response: Any, model: str) -> Message:
    candidate = (getattr(response, "candidates", None) or [None])[0]
    blocks: list[Any] = []
    parts = getattr(getattr(candidate, "content", None), "parts", None) or []
    for index, part in enumerate(parts):
        call = getattr(part, "function_call", None)
        if call is not None:
            args = getattr(call, "args", None) or {}
            blocks.append(
                ToolUseBlock(getattr(call, "id", None) or f"call_{index}", call.name, dict(args), signature=getattr(part, "thought_signature", None))
            )
        elif getattr(part, "text", None) and not getattr(part, "thought", False):
            blocks.append(TextBlock(part.text))
    reason = getattr(getattr(candidate, "finish_reason", None), "name", None) or str(getattr(candidate, "finish_reason", "") or "STOP")
    stop = GEMINI_STOPS.get(reason, "end_turn") if candidate is not None else "refusal"
    if stop == "end_turn" and any(isinstance(block, ToolUseBlock) for block in blocks):
        stop = "tool_use"
    usage = getattr(response, "usage_metadata", None)
    return Message(
        content=blocks,
        model=model,
        stop_reason=stop,
        # Thinking tokens are billed as output but counted apart from the candidates.
        usage=Usage(
            getattr(usage, "prompt_token_count", 0) or 0,
            (getattr(usage, "candidates_token_count", 0) or 0) + (getattr(usage, "thoughts_token_count", 0) or 0),
        ),
    )


def gemini_create(client: Any, model: str, messages, max_tokens, system, tools, effort) -> Message:
    from google.genai import errors

    contents = to_gemini_contents(messages)
    config = gemini_config(max_tokens, system, tools, effort)
    try:
        response = client.models.generate_content(model=model, contents=contents, config=config)
    except errors.ClientError:
        if "thinking_config" not in config:
            raise
        logger.warning("Timely rejected the thinking level for %s; calling again without it", model)
        config.pop("thinking_config")
        response = client.models.generate_content(model=model, contents=contents, config=config)
    return gemini_message(response, model)


# --- Anthropic (Claude) ----------------------------------------------------------------


def anthropic_create(client: Any, model: str, messages, max_tokens, system, tools, output_config) -> Any:
    import anthropic

    params: dict[str, Any] = {"model": model, "max_tokens": max_tokens, "messages": messages}
    if system:
        params["system"] = system
    if output_config:
        params["output_config"] = output_config
    if tools:
        params["tools"] = tools
    try:
        return client.messages.create(**params)
    except anthropic.BadRequestError:
        if not any(_is_web_search(tool) for tool in tools or []):
            raise
        logger.warning("Timely rejected the web search tool for %s; calling again without it", model)
        rest = [tool for tool in tools if not _is_web_search(tool)]
        if rest:
            params["tools"] = rest
        else:
            params.pop("tools")
        return client.messages.create(**params)


# --- The client ------------------------------------------------------------------------


class _Messages:
    def __init__(self, owner: "TimelyClient"):
        self._owner = owner

    def create(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int,
        system: str | None = None,
        tools: list[dict[str, Any]] | None = None,
        output_config: dict[str, Any] | None = None,
        **_ignored: Any,  # betas, fallbacks: Anthropic's own refusal fallback
    ) -> Any:
        name = route(model)
        client = self._owner.sdk(name)
        effort = (output_config or {}).get("effort")
        if name == "anthropic":
            return anthropic_create(client, model, messages, max_tokens, system, tools, output_config)
        if name == "google":
            return gemini_create(client, model, messages, max_tokens, system, tools, effort)
        return chat_create(client, name, model, messages, max_tokens, system, tools, effort)


class _Beta:
    def __init__(self, owner: "TimelyClient"):
        self.messages = _Messages(owner)


class TimelyClient:
    """client.beta.messages.create(...) (and client.messages) like anthropic.Anthropic,
    sent to the Timely address of the model's company."""

    def __init__(self, key: str | None = None, *, timeout: float = 120.0):
        key = key or api_key()
        if not key:
            raise ValueError("TIMELYGPT_API_KEY is empty: put the Timely GPT API key in .env")
        self._key, self._timeout = key, timeout
        self._sdks: dict[str, Any] = {}
        # Threads share this client; SDKs are made, and their parts imported, under a lock.
        self._lock = threading.Lock()
        self.beta = _Beta(self)
        self.messages = self.beta.messages

    def sdk(self, route_name: str) -> Any:
        with self._lock:
            if route_name not in self._sdks:
                self._sdks[route_name] = self._make(route_name)
            return self._sdks[route_name]

    def _make(self, route_name: str) -> Any:
        url = base_url(route_name)
        if route_name == "anthropic":
            import anthropic

            client = anthropic.Anthropic(api_key=self._key, base_url=url, timeout=self._timeout, max_retries=MAX_RETRIES)
            client.messages
            return client
        if route_name == "google":
            from google import genai
            from google.genai import types

            options = types.HttpOptions(
                base_url=url, timeout=int(self._timeout * 1000), retry_options=types.HttpRetryOptions(attempts=MAX_RETRIES)
            )
            client = genai.Client(api_key=self._key, http_options=options)
            client.models
            return client
        from openai import OpenAI

        client = OpenAI(api_key=self._key, base_url=url, timeout=self._timeout, max_retries=MAX_RETRIES)
        client.chat.completions
        return client
