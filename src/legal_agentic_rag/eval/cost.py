"""What an evaluation run's model calls cost, and the meters that stop a run.

List prices in USD per 1M tokens (input, output), as published by each company (Timely
charges its own credits; these are for the caps, not the bill). Output tokens include
thinking. A model not listed is charged as claude-opus-5-5 (4.00, 20.00), to err high.

Two meters read this one price table:
- CostCap, in won: input and output tokens. It stops a run before the next call once the
  total reaches --max-cost-krw (evaluate_trust, compare_baselines, regrade_claims,
  compare_contract_baseline); evaluate_contract reads its total between contracts.
- UsdMeter, in dollars: also prompt-cache tokens and Claude's web search fee, safe across
  threads, with what the current thread's calls cost. The KLAC runs (--max-usd) stop
  between questions on it.
They stay two because they price cache tokens and web searches differently, and one
meter for both would move the point where one kind of run stops.
"""

import threading
from typing import Any, Callable

PRICES = {
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
    # Second judge of the 2026-11-26 claim grades (D-67)
    "claude-haiku-5-5": (0.10, 0.50),
    # 2026-11-19 cross-model rerun of the 11-16 assessment (docs/updates/2026-11-19-cross-model-eval.md)
    "gpt-6.2-sol": (2.00, 10.00),
    "gemini-4-neon": (3.00, 15.00),
    "solar-pro4": (0.30, 1.20),
    "solar-mini4": (0.30, 1.20),  # no published price found; charged as solar-pro4 to err high
    "text-embedding-3-small": (0.02, 0.0),
}
UNKNOWN_PRICE = (4.00, 20.00)
KRW_PER_USD = 1400
# Claude's web search tool (llm.WEB_SEARCH_TOOL), per search.
WEB_SEARCH_USD = 10.00 / 1000
# Prompt-cache tokens as a share of the input price: written to the cache, read from it.
CACHE_WRITE_SHARE = 1.25
CACHE_READ_SHARE = 0.1


def usd(model: str, tokens_in: float, tokens_out: float) -> float:
    """The list price, in USD, of so many input and output tokens of one model."""
    price_in, price_out = PRICES.get(model, UNKNOWN_PRICE)
    return (tokens_in * price_in + tokens_out * price_out) / 1_000_000


def _watch(resource: Any, add: Callable[[str, Any], None], before: Callable[[], None] | None = None) -> None:
    """resource.create (client.beta.messages or embeddings) now runs before() first, then
    the call, then add(model, usage)."""
    create = resource.create

    def call(*args, **kwargs):
        if before is not None:
            before()
        response = create(*args, **kwargs)
        add(kwargs.get("model", ""), getattr(response, "usage", None))
        return response

    resource.create = call


class CostCap:
    """Adds up what the text model calls (and, if given, the OpenAI embedding calls) cost and
    stops the run before the next call once the total passes the cap. With no cap it only
    counts (evaluate_contract stops between contracts itself)."""

    def __init__(self, client: Any, embedder: Any = None, max_krw: float = float("inf")):
        self.max_krw, self.krw, self.calls = max_krw, 0.0, 0
        self.input_tokens, self.output_tokens = 0, 0
        resources = [client.beta.messages] + ([embedder.embeddings] if embedder is not None else [])
        for resource in resources:
            _watch(resource, self.add, self._check)

    def add(self, model: str, usage: Any) -> None:
        # Embeddings and Chat Completions report prompt/completion tokens; the others input/output.
        tokens_in = getattr(usage, "prompt_tokens", None) or getattr(usage, "input_tokens", 0) or 0
        tokens_out = getattr(usage, "completion_tokens", None) or getattr(usage, "output_tokens", 0) or 0
        self.krw += usd(model, tokens_in, tokens_out) * KRW_PER_USD
        self.input_tokens += tokens_in
        self.output_tokens += tokens_out
        self.calls += 1

    def _check(self) -> None:
        if self.krw >= self.max_krw:
            raise SystemExit(f"Stopped at the cost cap: {self.krw:.0f} KRW over {self.calls} calls")


class UsdMeter:
    """Prices every Claude call (and, if given, every embedding call) as it returns, in USD:
    input tokens plus cache writes at 1.25x and cache reads at 0.1x the input price, output
    tokens (with thinking), and web searches. Safe to share between threads; local.usd is
    what the calls of the current thread cost since it was last set to 0 (one question's
    cost when questions run in parallel). It does not stop anything: the KLAC runs compare
    usd with --max-usd between questions."""

    def __init__(self, client: Any, embedder: Any = None):
        self.usd, self.calls = 0.0, 0
        self.tokens = {"claude_in": 0, "claude_out": 0, **({"embed": 0} if embedder is not None else {}), "web_searches": 0}
        self.lock, self.local = threading.Lock(), threading.local()
        _watch(client.beta.messages, self.add)
        if embedder is not None:
            _watch(embedder.embeddings, self.add)

    def add(self, model: str, usage: Any) -> None:
        if usage is None:
            return
        if hasattr(usage, "prompt_tokens"):  # OpenAI embeddings
            spent = usd(model, usage.prompt_tokens, 0)
            with self.lock:
                self.tokens["embed"] = self.tokens.get("embed", 0) + usage.prompt_tokens
                self.usd += spent
                self.calls += 1
        else:
            tokens_in = (
                (getattr(usage, "input_tokens", 0) or 0)
                + (getattr(usage, "cache_creation_input_tokens", 0) or 0) * CACHE_WRITE_SHARE
                + (getattr(usage, "cache_read_input_tokens", 0) or 0) * CACHE_READ_SHARE
            )
            tokens_out = getattr(usage, "output_tokens", 0) or 0
            searches = getattr(getattr(usage, "server_tool_use", None), "web_search_requests", 0) or 0
            spent = usd(model, tokens_in, tokens_out) + searches * WEB_SEARCH_USD
            with self.lock:
                self.tokens["claude_in"] += int(tokens_in)
                self.tokens["claude_out"] += tokens_out
                self.tokens["web_searches"] += searches
                self.usd += spent
                self.calls += 1
        self.local.usd = getattr(self.local, "usd", 0.0) + spent
