"""One price table (cost.PRICES) and two meters (cost.CostCap, cost.UsdMeter) replace the four
meters the scripts had (RF-2). Each old meter is copied here as it was, fed the same
replies as its replacement, and the two must agree after every call: same total, same
tokens, same point where the run stops.
"""

import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import Any

import pytest

from legal_agentic_rag.eval import cost
from legal_agentic_rag.eval.cost import CostCap, UsdMeter

# --- the old meters, copied unchanged -------------------------------------------------

# scripts/grade_klac.py (PRICES, WEB_SEARCH_USD, CostTracker); grade_klac_standalone.py imported both.
OLD_KLAC_PRICES = {
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
    "text-embedding-3-small": (0.02, 0.0),
}
OLD_WEB_SEARCH_USD = 10.00 / 1000


class OldCostTracker:
    def __init__(self, claude, embedder):
        self.usd, self.calls = 0.0, 0
        self.tokens = {"claude_in": 0, "claude_out": 0, "embed": 0, "web_searches": 0}
        claude.beta.messages.create = self._wrap(claude.beta.messages.create)
        embedder.embeddings.create = self._wrap(embedder.embeddings.create)

    def _wrap(self, create):
        def call(*args, **kwargs):
            response = create(*args, **kwargs)
            self.add(kwargs.get("model", ""), getattr(response, "usage", None))
            return response

        return call

    def add(self, model: str, usage) -> None:
        if usage is None:
            return
        price_in, price_out = OLD_KLAC_PRICES.get(model, (4.00, 20.00))
        if hasattr(usage, "prompt_tokens"):  # OpenAI embeddings
            self.tokens["embed"] += usage.prompt_tokens
            self.usd += usage.prompt_tokens * price_in / 1e6
        else:
            tokens_in = (
                (getattr(usage, "input_tokens", 0) or 0)
                + (getattr(usage, "cache_creation_input_tokens", 0) or 0) * 1.25
                + (getattr(usage, "cache_read_input_tokens", 0) or 0) * 0.1
            )
            tokens_out = getattr(usage, "output_tokens", 0) or 0
            searches = getattr(getattr(usage, "server_tool_use", None), "web_search_requests", 0) or 0
            self.tokens["claude_in"] += int(tokens_in)
            self.tokens["claude_out"] += tokens_out
            self.tokens["web_searches"] += searches
            self.usd += (tokens_in * price_in + tokens_out * price_out) / 1e6 + searches * OLD_WEB_SEARCH_USD
        self.calls += 1


# scripts/grade_klac_standalone.py
class OldSpend:
    def __init__(self, client):
        self.usd, self.lock, self.local = 0.0, threading.Lock(), threading.local()
        self.tokens = {"claude_in": 0, "claude_out": 0, "web_searches": 0}
        create = client.beta.messages.create

        def call(*args, **kwargs):
            response = create(*args, **kwargs)
            self._add(kwargs.get("model", ""), response.usage)
            return response

        client.beta.messages.create = call

    def _add(self, model, usage):
        price_in, price_out = OLD_KLAC_PRICES.get(model, (4.00, 20.00))
        tokens_in = (
            (usage.input_tokens or 0)
            + (getattr(usage, "cache_creation_input_tokens", 0) or 0) * 1.25
            + (getattr(usage, "cache_read_input_tokens", 0) or 0) * 0.1
        )
        searches = getattr(getattr(usage, "server_tool_use", None), "web_search_requests", 0) or 0
        usd = (tokens_in * price_in + (usage.output_tokens or 0) * price_out) / 1e6 + searches * OLD_WEB_SEARCH_USD
        with self.lock:
            self.usd += usd
            self.tokens["web_searches"] += searches
            self.tokens["claude_in"] += int(tokens_in)
            self.tokens["claude_out"] += usage.output_tokens or 0
        self.local.usd = getattr(self.local, "usd", 0.0) + usd


# scripts/evaluate_contract.py
INPUT_USD_PER_M, OUTPUT_USD_PER_M, KRW_PER_USD = 2.00, 10.00, 1400


class OldMetered:
    def __init__(self, client: Any):
        self.client, self.input_tokens, self.output_tokens = client, 0, 0
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kwargs: Any) -> Any:
        message = self.client.beta.messages.create(**kwargs)
        usage = getattr(message, "usage", None)
        self.input_tokens += getattr(usage, "input_tokens", 0) or 0
        self.output_tokens += getattr(usage, "output_tokens", 0) or 0
        return message

    @property
    def krw(self) -> float:
        return (self.input_tokens * INPUT_USD_PER_M + self.output_tokens * OUTPUT_USD_PER_M) / 1e6 * KRW_PER_USD


# eval/cost.py before RF-2
OLD_PRICES = {
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
    "gpt-6.2-sol": (2.00, 10.00),
    "gemini-4-neon": (3.00, 15.00),
    "solar-pro4": (0.30, 1.20),
    "solar-mini4": (0.30, 1.20),
    "text-embedding-3-small": (0.02, 0.0),
}


class OldCostCap:
    def __init__(self, client: Any, embedder: Any = None, max_krw: float = float("inf")):
        self.max_krw, self.krw, self.calls = max_krw, 0.0, 0
        resources = [client.beta.messages] + ([embedder.embeddings] if embedder is not None else [])
        for resource in resources:
            resource.create = self._wrap(resource.create)

    def add(self, model: str, usage: Any) -> None:
        price_in, price_out = OLD_PRICES.get(model, (4.00, 20.00))
        tokens_in = getattr(usage, "prompt_tokens", None) or getattr(usage, "input_tokens", 0) or 0
        tokens_out = getattr(usage, "completion_tokens", None) or getattr(usage, "output_tokens", 0) or 0
        self.krw += (tokens_in * price_in + tokens_out * price_out) / 1_000_000 * 1400
        self.calls += 1

    def _wrap(self, create):
        def call(*args, **kwargs):
            if self.krw >= self.max_krw:
                raise SystemExit(f"Stopped at the cost cap: {self.krw:.0f} KRW over {self.calls} calls")
            response = create(*args, **kwargs)
            self.add(kwargs.get("model", ""), getattr(response, "usage", None))
            return response

        return call


# --- fake clients ------------------------------------------------------------------


def claude_usage(input_tokens, output_tokens, cache_write=0, cache_read=0, searches=0):
    return SimpleNamespace(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_creation_input_tokens=cache_write,
        cache_read_input_tokens=cache_read,
        server_tool_use=SimpleNamespace(web_search_requests=searches) if searches else None,
    )


def embed_usage(tokens):
    return SimpleNamespace(prompt_tokens=tokens, total_tokens=tokens)


class Resource:
    """client.beta.messages or client.embeddings: create returns the usage it is given."""

    def create(self, **kwargs):
        return SimpleNamespace(usage=kwargs.pop("usage_for_test"))


def clients():
    claude = SimpleNamespace(beta=SimpleNamespace(messages=Resource()))
    embedder = SimpleNamespace(embeddings=Resource())
    return claude, embedder


# A KLAC question: the service's embedding, rewording, source check and answer, then the
# judge (grade_klac.py); a web search answer (grade_klac_standalone.py --web); cache reads.
KLAC_QUESTIONS = [
    [
        ("embed", "text-embedding-3-small", embed_usage(37)),
        ("claude", "claude-sonnet-5-5", claude_usage(1_204, 311)),
        ("claude", "claude-sonnet-5-5", claude_usage(9_876, 1_533, cache_write=2_048)),
        ("claude", "claude-sonnet-5-5", claude_usage(14_310, 3_377, cache_read=2_048)),
        ("claude", "claude-sonnet-5-5", claude_usage(3_002, 455)),
    ],
    [
        ("claude", "claude-opus-5-5", claude_usage(25_000, 7_777, searches=3)),
        ("claude", "claude-sonnet-5-5", claude_usage(4_100, 600)),
    ],
    [
        ("embed", "text-embedding-3-small", embed_usage(1)),
        ("claude", "claude-sonnet-5-5", None),  # a reply without usage
        ("claude", "claude-future-6", claude_usage(1_000, 1_000, cache_write=10, cache_read=10, searches=1)),
    ],
    [
        ("claude", "claude-sonnet-5-5", claude_usage(0, 0)),
        ("claude", "claude-opus-5-5", claude_usage(120_000, 30_000, cache_read=99_999)),
    ],
]


def call(claude, embedder, kind, model, usage):
    resource = embedder.embeddings if kind == "embed" else claude.beta.messages
    resource.create(model=model, usage_for_test=usage)


def klac_stop(total, most_per_question, stop_usd, max_usd):
    """scripts/grade_klac.py, before each question."""
    if total >= stop_usd:
        return "stop"
    if total + most_per_question > max_usd:
        return "max"
    return None


def test_usd_meter_matches_grade_klac_cost_tracker_call_by_call():
    old_claude, old_embedder = clients()
    new_claude, new_embedder = clients()
    old, new = OldCostTracker(old_claude, old_embedder), UsdMeter(new_claude, new_embedder)
    assert list(new.tokens) == list(old.tokens)  # the summary prints this dict
    for question in KLAC_QUESTIONS:
        for kind, model, usage in question:
            call(old_claude, old_embedder, kind, model, usage)
            call(new_claude, new_embedder, kind, model, usage)
            assert new.usd == old.usd  # the same arithmetic, so the same float
            assert new.tokens == old.tokens and new.calls == old.calls
    assert old.usd > 1.0 and old.tokens["web_searches"] == 4 and old.tokens["embed"] == 38


@pytest.mark.parametrize("prior_usd", [0.0, 0.9, 2.5])
@pytest.mark.parametrize("stop_usd,max_usd", [(0.5, 0.6), (1.2, 1.5), (2.0, 3.0), (4.5, 5.0), (100.0, 100.0)])
def test_grade_klac_stops_at_the_same_question(prior_usd, stop_usd, max_usd):
    def run(meter_class):
        claude, embedder = clients()
        meter = meter_class(claude, embedder)
        most, decisions = 0.0, []
        for question in KLAC_QUESTIONS * 3:
            decisions.append(klac_stop(prior_usd + meter.usd, most, stop_usd, max_usd))
            if decisions[-1]:
                break
            before = meter.usd
            for step in question:
                call(claude, embedder, *step)
            most = max(most, meter.usd - before)
        return decisions, meter.usd

    assert run(UsdMeter) == run(OldCostTracker)


def standalone_question(meter, claude, question):
    """grade_klac_standalone.run: reset this thread's spend, make the calls, return it."""
    meter.local.usd = 0.0
    for kind, model, usage in question:
        if kind == "claude":  # the standalone run has no embedder
            claude.beta.messages.create(model=model, usage_for_test=usage)
    return meter.local.usd


def claude_only(question):
    # OldSpend read response.usage.input_tokens directly; it never saw a reply without usage.
    return [step for step in question if step[0] == "claude" and step[2] is not None]


def test_usd_meter_matches_grade_klac_standalone_spend():
    old_claude, _ = clients()
    new_claude, _ = clients()
    old, new = OldSpend(old_claude), UsdMeter(new_claude)
    assert list(new.tokens) == list(old.tokens)  # no "embed" without an embedder
    for question in map(claude_only, KLAC_QUESTIONS):
        assert standalone_question(new, new_claude, question) == standalone_question(old, old_claude, question)
        assert new.usd == old.usd and new.tokens == old.tokens


def test_usd_meter_keeps_each_threads_spend_apart():
    questions = [claude_only(q) for q in KLAC_QUESTIONS] * 5

    def run(meter_class):
        claude, _ = clients()
        meter = meter_class(claude)
        with ThreadPoolExecutor(max_workers=6) as pool:
            per_question = list(pool.map(lambda q: standalone_question(meter, claude, q), questions))
        return meter, per_question

    old, old_each = run(OldSpend)
    new, new_each = run(UsdMeter)
    assert new_each == old_each  # each question's own cost, whatever ran beside it
    assert new.tokens == old.tokens
    assert new.usd == pytest.approx(old.usd, rel=1e-12)  # threads may add in another order


@pytest.mark.parametrize("max_usd", [0.3, 1.0, 2.5, 6.8])
def test_grade_klac_standalone_stops_at_the_same_question(max_usd):
    workers = 6

    def run(meter_class):
        claude, _ = clients()
        meter = meter_class(claude)
        most, done = 0.0, 0
        for question in [claude_only(q) for q in KLAC_QUESTIONS] * 3:
            if meter.usd + max(most, 0.05) * workers > max_usd:  # grade_klac_standalone.run
                break
            most = max(most, standalone_question(meter, claude, question))
            done += 1
        return done, meter.usd

    assert run(UsdMeter) == run(OldSpend)


CONTRACT_REPLIES = [claude_usage(3_512, 1_870), claude_usage(4_001, 2_222), claude_usage(2_960, 905), claude_usage(5_555, 3_333)] * 4


@pytest.mark.parametrize("max_cost_krw", [0, 50, 120, 300, 2000])
def test_cost_cap_counts_a_contract_run_like_evaluate_contracts_metered(max_cost_krw):
    def run(make):
        client = SimpleNamespace(beta=SimpleNamespace(messages=Resource()))
        meter, client = make(client)
        checked = 0
        for usage in CONTRACT_REPLIES:  # evaluate_contract.main, one call per contract
            if meter.krw > max_cost_krw:
                break
            client.beta.messages.create(model="claude-sonnet-5-5", usage_for_test=usage)
            checked += 1
        return checked, meter.input_tokens, meter.output_tokens, meter.krw

    def old(client):
        metered = OldMetered(client)
        return metered, metered

    def new(client):
        return CostCap(client), client

    old_checked, old_in, old_out, old_krw = run(old)
    new_checked, new_in, new_out, new_krw = run(new)
    assert (new_checked, new_in, new_out) == (old_checked, old_in, old_out)
    # Metered priced the token totals once, CostCap adds each call: equal up to float rounding.
    assert new_krw == pytest.approx(old_krw, rel=1e-12) and round(new_krw) == round(old_krw)


CAP_REPLIES = [
    ("claude", "claude-sonnet-5-5", claude_usage(10_000, 2_000)),
    ("embed", "text-embedding-3-small", embed_usage(5_000)),
    ("claude", "gpt-6.2-sol", SimpleNamespace(prompt_tokens=7_000, completion_tokens=900)),
    ("claude", "solar-pro4", claude_usage(30_000, 4_000, cache_read=1_000, searches=2)),
    ("claude", "unknown-model", claude_usage(1_000, 100)),
    ("claude", "claude-opus-5-5", None),
    ("claude", "gemini-4-neon", claude_usage(20_000, 8_000)),
] * 3


@pytest.mark.parametrize("max_krw", [float("inf"), 0, 100, 400, 1_000])
def test_cost_cap_is_unchanged(max_krw):
    def run(cap_class):
        claude, embedder = clients()
        cap = cap_class(claude, embedder, max_krw)
        totals = []
        for step in CAP_REPLIES:
            try:
                call(claude, embedder, *step)
            except SystemExit as stop:
                return totals, str(stop)
            totals.append((cap.krw, cap.calls))
        return totals, None

    assert run(CostCap) == run(OldCostCap)


def test_one_price_table():
    # Models priced after RF-2 may be added; the ones RF-2 moved keep their prices.
    assert {m: p for m, p in cost.PRICES.items() if m in OLD_PRICES} == OLD_PRICES and cost.UNKNOWN_PRICE == (4.00, 20.00) and cost.KRW_PER_USD == 1400
    for model, price in OLD_KLAC_PRICES.items():
        assert cost.PRICES[model] == price  # the KLAC table was a part of it
    assert cost.WEB_SEARCH_USD == OLD_WEB_SEARCH_USD
    assert cost.usd("claude-sonnet-5-5", 1_000_000, 1_000_000) == 12.0
    assert cost.usd("no-such-model", 1_000_000, 0) == 4.0


def test_the_klac_meter_now_prices_other_companies_from_the_table():
    """The one change: the KLAC meters priced every model missing from their three-row table
    as Opus. They now read the shared table, so GPT, Gemini and Solar cost their list
    price. The KLAC runs call Claude only."""
    claude, embedder = clients()
    old_claude, old_embedder = clients()
    new, old = UsdMeter(claude, embedder), OldCostTracker(old_claude, old_embedder)
    call(claude, embedder, "claude", "gpt-6.2-sol", claude_usage(1_000_000, 0))
    call(old_claude, old_embedder, "claude", "gpt-6.2-sol", claude_usage(1_000_000, 0))
    assert (new.usd, old.usd) == (2.0, 4.0)


def test_the_two_meters_differ_on_web_search_and_cache_tokens():
    """Why CostCap and UsdMeter stay two: one meter would move one kind of run's stop."""
    claude, _ = clients()
    other, _ = clients()
    cap, meter = CostCap(claude), UsdMeter(other)
    usage = claude_usage(1_000_000, 0, cache_read=1_000_000, searches=100)
    claude.beta.messages.create(model="claude-sonnet-5-5", usage_for_test=usage)
    other.beta.messages.create(model="claude-sonnet-5-5", usage_for_test=usage)
    assert cap.krw == 2.0 * 1400  # input tokens only
    assert meter.usd == pytest.approx(2.0 + 0.2 + 1.0)  # + cache reads at 0.1x + 100 searches
