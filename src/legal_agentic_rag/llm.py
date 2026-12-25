"""Every model call that reads or writes text goes to Claude through the Anthropic SDK.

Answers, the rewording, the source check, case facts, rule checks, web search and the
evaluation's judges all call one model, Claude Sonnet 5.5 (settings.chat_model). Only
the embeddings stay with OpenAI (text-embedding-3-small): the 3.9M stored vectors were
made with it, and a question must be embedded the same way to be compared with them.

A policy refusal is retried on another Claude model by the API itself
(fallbacks="default"); if that one refuses too, Refused is raised, like any API error.

LLM_PROVIDER=timely sends the same calls to Timely GPT instead (timely.py), with
TIMELYGPT_API_KEY and official model names (Claude through the Anthropic SDK at Timely's
address, Gemini through the Google Gen AI SDK, GPT and Solar through the OpenAI SDK),
but only when no Anthropic key is set: Anthropic comes first.
"""

import json
import logging
import os
from typing import Any

DEFAULT_MODEL = "claude-sonnet-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Thinking tokens count toward max_tokens; the replies here are a few hundred words.
MAX_TOKENS = 16000
# Short, structured reads (rewording, source check, classification, fact extraction,
# rule check): low effort keeps them quick. Answers and judges set their own.
SMALL_EFFORT = "low"
# Seconds one call may take. Answers took up to 35 s in tests; the SDK's default is ten
# minutes, and with its two retries a stalled call held a worker for half an hour.
TIMEOUT_SECONDS = 120.0
WEB_SEARCH_TOOL = {"type": "web_search_20260209", "name": "web_search", "max_uses": 3}


class Refused(RuntimeError):
    """The model, and the API's fallback model, declined the request."""


def provider() -> str:
    """"anthropic" or "timely". Anthropic comes first: LLM_PROVIDER=timely is used only
    when no Anthropic key is set (2026-11-10: a .env with LLM_PROVIDER=timely and no
    Timely key stopped every call, while the Anthropic key was there)."""
    value = (os.getenv("LLM_PROVIDER") or "anthropic").strip().lower()
    if value not in {"anthropic", "timely"}:
        raise ValueError("LLM_PROVIDER must be 'anthropic' or 'timely'")
    if value == "timely" and _anthropic_key():
        global _warned
        if not _warned:
            logging.getLogger(__name__).warning("LLM_PROVIDER=timely ignored: ANTHROPIC_API_KEY is set, and Anthropic comes first")
            _warned = True
        return "anthropic"
    return value


_warned = False


def _anthropic_key() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))


def make_client(api_key: str | None = None, *, provider_name: str | None = None) -> Any:
    """The text model client. With LLM_PROVIDER=timely, a TimelyClient that reads
    TIMELYGPT_API_KEY (an Anthropic key passed in is ignored). Otherwise the Anthropic client; with no key it reads ANTHROPIC_API_KEY (or an `ant auth` profile).
    A key not scoped to a workspace needs the workspace named on every request:
    ANTHROPIC_WORKSPACE_ID is sent as the anthropic-workspace-id header when set."""
    if (provider_name or provider()) == "timely":
        from legal_agentic_rag.timely import TimelyClient

        return TimelyClient(timeout=TIMEOUT_SECONDS)
    import anthropic

    options: dict[str, Any] = {"timeout": TIMEOUT_SECONDS}
    if api_key:
        options["api_key"] = api_key
    workspace = os.getenv("ANTHROPIC_WORKSPACE_ID", "").strip()
    if workspace:
        options["default_headers"] = {"anthropic-workspace-id": workspace}
    client = anthropic.Anthropic(**options)
    # The SDK imports its resources on first use; threads share this client, and two
    # first imports at the same time can deadlock. Import them now, on one thread.
    client.beta.messages
    return client


def create(
    client: Any,
    model: str,
    messages: list[dict[str, Any]],
    *,
    system: str | None = None,
    tools: list[dict[str, Any]] | None = None,
    effort: str | None = None,
    max_tokens: int = MAX_TOKENS,
) -> Any:
    """One Messages API call with the refusal fallback on."""
    extra: dict[str, Any] = {}
    if system:
        extra["system"] = system
    if tools:
        extra["tools"] = tools
    if effort:
        extra["output_config"] = {"effort": effort}
    return client.beta.messages.create(
        model=model,
        max_tokens=max_tokens,
        messages=messages,
        betas=[FALLBACK_BETA],
        fallbacks="default",
        **extra,
    )


def text_of(message: Any) -> str:
    """The reply's text blocks joined; Refused when the whole chain declined."""
    if getattr(message, "stop_reason", None) == "refusal":
        raise Refused(str(getattr(getattr(message, "stop_details", None), "category", "") or "refusal"))
    return "".join(block.text for block in message.content if getattr(block, "type", None) == "text").strip()


def ask(
    client: Any,
    model: str,
    user: str,
    system: str | None = None,
    *,
    effort: str | None = None,
    tools: list[dict[str, Any]] | None = None,
) -> str:
    """One question, one text reply."""
    message = create(client, model, [{"role": "user", "content": user}], system=system, tools=tools, effort=effort)
    return text_of(message)


def read_image(client: Any, model: str, media_type: str, data: str, system: str, prompt: str) -> str:
    """The text Claude reads from one base64 image (a photo or scan of a document, D-68).
    The image goes in a content block like any other call through create()."""
    block = {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}}
    message = create(client, model, [{"role": "user", "content": [block, {"type": "text", "text": prompt}]}], system=system)
    return text_of(message)


def ask_json(client: Any, model: str, user: str, system: str | None = None, *, effort: str | None = SMALL_EFFORT) -> str:
    """A reply that should be one JSON object, as its JSON text. The prompts ask for JSON;
    Claude may still wrap it in a code fence or a sentence, which is cut away here so
    the callers' json.loads reads it."""
    return json_text(ask(client, model, user, system, effort=effort))


def client_for(model: str) -> Any:
    """The client for one named model, whatever LLM_PROVIDER says (evaluation runs that
    compare models): Claude through the Anthropic API when its key is set (Anthropic
    first); every other model, and Claude without that key, through Timely."""
    if model.startswith("claude-") and _anthropic_key():
        return make_client(provider_name="anthropic")
    from legal_agentic_rag.timely import route

    route(model)  # unknown or retired names raise here, before any call
    return make_client(provider_name="timely")


def json_text(text: str) -> str:
    """The JSON object in a reply: the reply itself if it parses, else the span from the
    first "{" to the last "}"; the reply unchanged when neither parses."""
    for candidate in (text, text[text.find("{"): text.rfind("}") + 1]):
        try:
            json.loads(candidate)
            return candidate
        except (json.JSONDecodeError, ValueError):
            continue
    return text


def key_variable() -> str:
    """The .env variable that holds the text model key for the chosen provider."""
    return "TIMELYGPT_API_KEY" if provider() == "timely" else "ANTHROPIC_API_KEY"


def has_key() -> bool:
    if provider() == "timely":
        from legal_agentic_rag.timely import api_key

        return bool(api_key())
    return _anthropic_key()
