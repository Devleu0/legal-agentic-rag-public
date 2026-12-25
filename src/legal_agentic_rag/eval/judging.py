"""Judges from more than one company, blind answers, and how far judges agree.

A single judge from the same company as the model it compares against, reading our
answer with its steps card under it, may favour one format or one length. This module
lets the scenario scorer (scripts/evaluate_scenarios.py) and the independent answer
key (scripts/independent_answer_key.py):

- call Claude (llm.py) and, as a second company's judge, Google's Gemini through its
  OpenAI-style endpoint; a model whose company's key is not in .env is skipped and
  reported. GPT is not used (2026-11-05: every text model is Claude Sonnet 5.5);
- turn every answer into the same plain text with no system names (blind);
- take the majority of several judges and measure how often they agree, and whether
  longer answers score higher.
"""

import json
import math
import os
import re
from itertools import combinations
from typing import Any, Callable

from legal_agentic_rag import llm

# model name prefix -> (key variable, OpenAI-style endpoint; None for Claude, called with its own SDK)
PROVIDERS = {
    "claude-": ("ANTHROPIC_API_KEY", None),
    "gemini-": ("GEMINI_API_KEY", "https://generativelanguage.googleapis.com/v1beta/openai/"),
}
# Used when the key is present and no judge list is given: one model per other company.
# Flash Lite: gemini-2.5-pro is no longer offered to new users and the free tier of
# gemini-3.6-flash allows 20 requests a day (docs/decisions.md D-53).
OTHER_COMPANY_JUDGES = {"GEMINI_API_KEY": "gemini-3.5-flash-lite"}


def provider(model: str) -> tuple[str, str | None]:
    """With LLM_PROVIDER=timely (and no Anthropic key), Claude judges go through Timely
    (llm.py -> timely.py); Timely model names carry no company prefix since 2026-11-18."""
    for prefix, found in PROVIDERS.items():
        if model.startswith(prefix):
            if prefix == "claude-" and llm.provider() == "timely":
                return ("TIMELYGPT_API_KEY", None)
            return found
    raise ValueError(f"unknown model company: {model}")


def company(model: str) -> str:
    provider(model)  # unknown companies raise
    return "Google" if model.startswith("gemini-") else "Anthropic"


def usable(models: list[str]) -> tuple[list[str], list[str]]:
    """The models whose company's key is set, and the missing key variables."""
    ready, missing = [], []
    for model in models:
        key = provider(model)[0]
        if os.getenv(key):
            ready.append(model)
        elif key not in missing:
            missing.append(key)
    return ready, missing


def default_judges(chat_models: list[str]) -> tuple[list[str], list[str]]:
    """The Claude judges plus one judge per other company whose key is set; also the
    keys that are missing (to report, so a person can add them)."""
    extra = [model for key, model in OTHER_COMPANY_JUDGES.items() if os.getenv(key)]
    missing = [key for key in OTHER_COMPANY_JUDGES if not os.getenv(key)]
    return [*chat_models, *extra], missing


_clients: dict[str, Any] = {}


def caller(model: str) -> Callable[[str, str], str]:
    """A function (system, user) -> reply text for the model. Claude goes through the
    Anthropic SDK (llm.py); Gemini through Google's OpenAI-style endpoint at temperature 0."""
    key, base_url = provider(model)
    if key not in _clients:
        if base_url is None:
            timely = key == "TIMELYGPT_API_KEY"
            _clients[key] = llm.make_client(None if timely else os.getenv(key), provider_name="timely" if timely else "anthropic")
        else:
            from openai import OpenAI

            _clients[key] = OpenAI(api_key=os.getenv(key), base_url=base_url)
            _clients[key].chat.completions  # import its parts now, before threads share it
    client = _clients[key]

    if base_url is None:
        return lambda system, user: llm.ask(client, model, user, system)

    def call(system: str, user: str) -> str:
        response = client.chat.completions.create(
            model=model,
            temperature=0,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        )
        return response.choices[0].message.content or ""

    return call


def json_object(text: str | None) -> dict[str, Any] | None:
    """The JSON object in a reply, also when a model wraps it in prose or a code fence."""
    text = text or ""
    for candidate in (text, text[text.find("{"): text.rfind("}") + 1]):
        try:
            data = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            return data
    return None


# Names that would tell a judge whose answer it reads.
SYSTEM_NAMES = re.compile(r"진흥\s*법률\s*에이전트|법률\s*에이전트|ChatGPT|GPT-?[0-9a-z.\-]*|OpenAI|오픈AI|Claude|클로드|Gemini|제미나이", re.I)


def plain(answer: str) -> str:
    """The answer as plain text in one shape: no markdown, every list item "- ", no
    headings marks, no system names, single blank lines. The words are kept."""
    text = SYSTEM_NAMES.sub("", answer or "")
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)  # links
    text = re.sub(r"(?m)^\s*[*+]\s+", "- ", text)  # "* item" before stars go
    text = re.sub(r"[*_`]{1,3}", "", text)  # bold, italics, code
    lines = []
    for line in text.splitlines():
        line = line.strip()
        line = re.sub(r"^#{1,6}\s*", "", line)
        line = re.sub(r"^>\s?", "", line)
        line = re.sub(r"^(?:[-•·▶※]|\d{1,2}[.)])\s+", "- ", line)
        if re.fullmatch(r"[-=|:\s]{3,}", line):  # rules and table borders
            continue
        line = line.strip("|").replace(" | ", " / ")
        lines.append(" ".join(line.split()))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def majority(votes: list[bool], tie: bool) -> bool:
    """True when more than half the judges say so; a tie gives `tie`."""
    yes = sum(votes)
    return tie if 2 * yes == len(votes) else 2 * yes > len(votes)


def cohen_kappa(a: list[bool], b: list[bool]) -> float | None:
    n = len(a)
    if not n:
        return None
    observed = sum(x == y for x, y in zip(a, b)) / n
    pa, pb = sum(a) / n, sum(b) / n
    expected = pa * pb + (1 - pa) * (1 - pb)
    return round((observed - expected) / (1 - expected), 3) if expected < 1 else None


def agreement(labels: dict[str, list[bool]]) -> dict[str, Any]:
    """labels: judge -> the same items' yes/no in the same order. Share of items all
    judges agree on, and for each pair the share they agree on and Cohen's kappa."""
    judges = list(labels)
    count = len(next(iter(labels.values()), []))
    all_agree = sum(len({labels[j][i] for j in judges}) == 1 for i in range(count))
    return {
        "items": count,
        "all_agree": all_agree,
        "all_agree_rate": round(all_agree / count, 3) if count else None,
        "pairs": [
            {
                "judges": [a, b],
                "agree_rate": round(sum(x == y for x, y in zip(labels[a], labels[b])) / count, 3) if count else None,
                "kappa": cohen_kappa(labels[a], labels[b]),
            }
            for a, b in combinations(judges, 2)
        ],
    }


def pearson(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    sy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if not sx or not sy:
        return None
    return round(sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy), 3)


def ranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=values.__getitem__)
    result = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            result[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return result


def spearman(xs: list[float], ys: list[float]) -> float | None:
    return pearson(ranks(xs), ranks(ys))


class MessagesClient:
    """caller(model) behind the Anthropic-shaped client.beta.messages.create that
    llm.ask / ask_json call, so code written for Claude (compare.judge) can be given a
    Gemini judge: system and the first user message go in, one text block comes out.
    Effort, betas and fallbacks are Claude's and are not sent."""

    def __init__(self, model: str):
        from types import SimpleNamespace

        self._call = caller(model)
        self._namespace = SimpleNamespace
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, *, messages: list[dict[str, Any]], system: str | None = None, **_: Any) -> Any:
        content = messages[0]["content"]
        user = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
        text = self._with_retries(lambda: self._call(system or "", user))
        block = self._namespace(type="text", text=text)
        return self._namespace(content=[block], stop_reason="end_turn")


    @staticmethod
    def _with_retries(call: Callable[[], str]) -> str:
        """Gemini's free tier allows a few requests a minute: on 429 wait and ask again,
        up to RETRIES times, then give up as any API error would."""
        import time

        from openai import RateLimitError

        for attempt in range(RETRIES + 1):
            try:
                return call()
            except RateLimitError:
                if attempt == RETRIES:
                    raise
                time.sleep(RETRY_SECONDS * (attempt + 1))
        raise AssertionError("unreachable")


RETRIES = 6
RETRY_SECONDS = 15


def judge_client(model: str, claude_client: Any) -> Any:
    """The client to judge with: the Claude one for a Claude model, else MessagesClient."""
    return claude_client if provider(model)[1] is None else MessagesClient(model)
