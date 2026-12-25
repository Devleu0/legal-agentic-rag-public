"""A stand-in for the Anthropic client: client.beta.messages.create(**kwargs) as llm.py calls it.

A reply is a string (one text block) or a message() for tool use. A call with no reply
raises, as an unreachable API would: the callers that fall back on failure (rewording,
source check, rule check, web search) then do.
"""

from types import SimpleNamespace
from typing import Any, Callable

Reply = Callable[[dict], Any] | str | None


def message(text: str = "", tool_uses: list[tuple[str, str, dict]] = (), stop_reason: str | None = None) -> Any:
    """A Messages API reply: an optional text block, then tool_use blocks (id, name, input)."""
    content = [SimpleNamespace(type="text", text=text)] if text else []
    content += [SimpleNamespace(type="tool_use", id=i, name=name, input=arguments) for i, name, arguments in tool_uses]
    return SimpleNamespace(content=content, stop_reason=stop_reason or ("tool_use" if tool_uses else "end_turn"))


def user_text(kwargs: dict) -> str:
    """The text of the request's first user message."""
    content = kwargs["messages"][0]["content"]
    return content if isinstance(content, str) else ""


class FakeClaude:
    def __init__(self, answer: Reply = None, other: Reply = None):
        """answer: the reply to calls without a system prompt (the answer, web search);
        other: the reply to calls with one (rewording, source check, case facts, judges)."""
        self.answer, self.other, self.calls = answer, other, []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        reply = self.other if "system" in kwargs else self.answer
        if reply is None:
            raise RuntimeError("no fake reply for this call")
        reply = reply(kwargs) if callable(reply) else reply
        return message(reply) if isinstance(reply, str) else reply
