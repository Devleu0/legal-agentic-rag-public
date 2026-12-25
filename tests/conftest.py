import pytest


@pytest.fixture(autouse=True)
def default_text_provider(monkeypatch):
    """Tests assume the default (Anthropic) text provider, whatever the local .env picks;
    tests of the Timely provider set LLM_PROVIDER=timely themselves."""
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
