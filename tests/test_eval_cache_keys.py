"""The evaluation caches keep their keys and files after the helpers moved to eval/runs.py.

Each test copies the key formula the script used before (RF-2) and checks that the script
now stores its answer under that same key, in a file that reads back the same, and that an
answer already in such a file is used without calling a model. A key made differently
would miss every cached answer and pay for it again (data/processed/eval_cache).
"""

import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from claude_fake import FakeClaude
from legal_agentic_rag.eval import judging
from legal_agentic_rag.eval.runs import JsonCache
from legal_agentic_rag.rewrite import PROMPT as REWRITE_PROMPT
from legal_agentic_rag.rewrite import Interpretation
from legal_agentic_rag.verify import PROMPT as VERIFY_PROMPT
from legal_agentic_rag.verify import QUOTE_RULE, Verification

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
_loaded: dict[str, object] = {}


def script(name):
    if name not in _loaded:
        spec = importlib.util.spec_from_file_location(f"script_{name}", SCRIPTS / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _loaded[name] = module
    return _loaded[name]


def no_model():
    """A client whose every call fails: a cache hit must not reach it."""
    return FakeClaude()


SCENARIO = {
    "id": "L01",
    "domain": "labor",
    "issue": "dismissal",
    "message": "사장님이 어제 문자로 내일부터 나오지 말래요.",
    "user_facts": {"workplace_size": "5명 이상", "start_date": "2026-06-01"},
    "actions": [{"id": "remedy", "text": "3개월 안에 구제신청"}],
    "wrong": [{"id": "small", "text": "5명 미만이라 구제신청 불가"}],
}


# --- scripts/evaluate_scenarios.py -------------------------------------------------


@pytest.mark.parametrize("system", ["claude", "claude_facts"])
def test_scenario_baseline_key(tmp_path, system):
    module = script("evaluate_scenarios")
    settings = SimpleNamespace(answer_model_name="claude-sonnet-5-5", answer_effort="medium")
    path = tmp_path / "scenario_baselines.json"
    text = module.situation(SCENARIO, module.BASELINES[system])
    old_key = hashlib.sha256("|".join([settings.answer_model_name, settings.answer_effort, module.BASELINE_PROMPT, text]).encode()).hexdigest()

    answers = module.run_baseline(settings, FakeClaude(other="답변"), system, [SCENARIO], path)
    assert answers == {"L01": "답변"}
    assert path.read_text(encoding="utf-8") == json.dumps({old_key: "답변"}, ensure_ascii=False)

    path.write_text(json.dumps({old_key: "저장된 답"}, ensure_ascii=False), encoding="utf-8")
    assert module.run_baseline(settings, no_model(), system, [SCENARIO], path) == {"L01": "저장된 답"}


@pytest.mark.parametrize("blind", [False, True])
def test_scenario_judgment_key(tmp_path, monkeypatch, blind):
    module = script("evaluate_scenarios")
    model, answer = "claude-sonnet-5-5", "부당해고 구제신청을 하세요."
    prompt = module.BLIND_JUDGE_PROMPT if blind else module.JUDGE_PROMPT
    old_key = hashlib.sha256("|".join([model, prompt, module.judge_prompt_input(SCENARIO, answer, blind)]).encode()).hexdigest()
    judgment = {"actions": {"remedy": True}, "wrong": {"small": False}, "reason": "맞음"}
    monkeypatch.setattr(judging, "caller", lambda model: None)
    monkeypatch.setattr(module, "judge", lambda call, scenario, answer, blind=False: judgment)
    path = tmp_path / "scenario_judgments.json"

    found, key = module.judge_all(model, [(SCENARIO, answer)], path, blind)
    assert key(SCENARIO, answer) == old_key and found == {old_key: judgment}
    assert path.read_text(encoding="utf-8") == json.dumps({old_key: judgment}, ensure_ascii=False)

    def must_not_judge(*args, **kwargs):
        raise AssertionError("judged an answer already in the cache")

    monkeypatch.setattr(module, "judge", must_not_judge)
    assert module.judge_all(model, [(SCENARIO, answer)], path, blind)[0] == {old_key: judgment}


# --- scripts/evaluate_trust.py ---------------------------------------------------------


def test_rewording_version_and_file(tmp_path, monkeypatch):
    module = script("evaluate_trust")
    model = "claude-sonnet-5-5"
    old_version = hashlib.sha256("|".join([model, REWRITE_PROMPT]).encode()).hexdigest()[:12]
    made = Interpretation(query="임대차 보증금 반환", articles=["제3조의2"], laws=["주택임대차보호법"])
    monkeypatch.setattr(module, "interpret", lambda question, client, model: made)
    path = tmp_path / "rewrites.json"

    result = module.cached_interpretations(None, model, ["보증금을 못 받았어요"], path)
    assert result == {"보증금을 못 받았어요": made}
    expected = {"보증금을 못 받았어요": {**made.to_dict(), "version": old_version}}
    assert path.read_text(encoding="utf-8") == json.dumps(expected, ensure_ascii=False, indent=1)

    monkeypatch.setattr(module, "interpret", lambda *args: pytest.fail("reworded a cached question"))
    assert module.cached_interpretations(None, model, ["보증금을 못 받았어요"], path) == result


def test_verification_key(tmp_path, monkeypatch):
    module = script("evaluate_trust")
    model, question = "claude-sonnet-5-5", "해고 예고는 며칠 전에?"
    sources = [
        {"id": "c1", "metadata": {"authority_type": "statute"}},
        {"id": "w1", "metadata": {"authority_type": "web"}},
        {"id": "c2", "metadata": {"authority_type": "precedent"}},
    ]
    ids = ["c1", "c2"]  # verify.candidates drops web results
    old_key = hashlib.sha256("|".join([model, VERIFY_PROMPT, str(QUOTE_RULE), question, *ids]).encode()).hexdigest()
    made = Verification(supporting=["c1"], checked=["c1", "c2"], quotes={"c1": "30일 전에 예고"})
    monkeypatch.setattr(module, "verify", lambda question, sources, client, model: made)
    path = tmp_path / "verifications.json"

    cache = module.VerificationCache(None, model, path)
    assert cache(question, sources) == made
    cache.save()
    assert path.read_text(encoding="utf-8") == json.dumps({old_key: made.to_dict()}, ensure_ascii=False)

    monkeypatch.setattr(module, "verify", lambda *args: pytest.fail("checked cached sources again"))
    assert module.VerificationCache(None, model, path)(question, sources) == made


def test_verification_cache_writes_every_25(tmp_path, monkeypatch):
    module = script("evaluate_trust")
    monkeypatch.setattr(module, "verify", lambda question, sources, client, model: Verification())
    path = tmp_path / "verifications.json"
    cache = module.VerificationCache(None, "claude-sonnet-5-5", path)
    for n in range(24):
        cache(f"q{n}", [])
    assert not path.exists()
    cache("q24", [])
    assert len(json.loads(path.read_text(encoding="utf-8"))) == 25


def test_a_failed_reading_is_not_cached(tmp_path, monkeypatch):
    # D-66: a verifier that could not be read is tried again next run, and counted.
    module = script("evaluate_trust")
    monkeypatch.setattr(module, "verify", lambda question, sources, client, model: Verification(failed=True))
    path = tmp_path / "verifications.json"
    cache = module.VerificationCache(None, "claude-sonnet-5-5", path)
    assert cache("해고 예고는?", [{"id": "c1", "metadata": {"authority_type": "statute"}}]).failed
    cache.save()
    assert json.loads(path.read_text(encoding="utf-8")) == {} and cache.failed == 1


def test_a_failed_rewording_stops_the_run_uncached(tmp_path):
    # D-66: the API's fallback (the question as written) must not be cached as the rewording.
    module = script("evaluate_trust")
    path = tmp_path / "rewrites.json"
    with pytest.raises(Exception):
        module.cached_interpretations(no_model(), "claude-sonnet-5-5", ["보증금을 못 받았어요"], path)
    assert not path.exists() or json.loads(path.read_text(encoding="utf-8")) == {}


def test_answer_key(tmp_path):
    module = script("evaluate_trust")
    model, effort, prompt = "claude-sonnet-5-5", "medium", "질문과 근거 [1] ..."
    old_key = hashlib.sha256("|".join([model, effort, prompt]).encode()).hexdigest()
    path = tmp_path / "answers.json"

    writer = module.AnswerCache(FakeClaude(answer="답 [1]"), model, effort, path)
    assert writer(prompt) == "답 [1]"
    writer.save()
    assert path.read_text(encoding="utf-8") == json.dumps({old_key: "답 [1]"}, ensure_ascii=False)
    assert module.AnswerCache(no_model(), model, effort, path)(prompt) == "답 [1]"


# --- scripts/compare_baselines.py ------------------------------------------------------


@pytest.mark.parametrize("system", ["claude", "claude_web", "alone"])
def test_baseline_answer_key(tmp_path, system):
    module = script("compare_baselines")
    model, effort, question = "claude-sonnet-5-5", "medium", "전세 보증금을 돌려받으려면?"
    old_key = hashlib.sha256("|".join([system, model, effort, module.BASELINE_PROMPT, question]).encode()).hexdigest()
    path = tmp_path / "eval_cache" / "baselines.json"

    assert module.ask_all(FakeClaude(answer="답"), model, effort, system, [question, question], path) == {question: "답"}
    assert path.read_text(encoding="utf-8") == json.dumps({old_key: "답"}, ensure_ascii=False)
    assert module.ask_all(no_model(), model, effort, system, [question], path) == {question: "답"}


@pytest.mark.parametrize(
    "item",
    [
        ("질문", "모범 답안", "답변"),
        ("질문", "모범 답안", "답변", "[근거 1] 근로기준법 제26조 …", "2026-11-21"),
    ],
)
def test_baseline_judgment_key(tmp_path, monkeypatch, item):
    module = script("compare_baselines")
    model = "gemini-3.5-flash-lite"
    prompt = module.GROUNDED_JUDGE_PROMPT if len(item) > 3 else module.JUDGE_PROMPT
    old_key = hashlib.sha256("|".join([model, prompt, *item]).encode()).hexdigest()
    judgment = {"verdict": "correct", "false_claim": False}
    monkeypatch.setattr(module, "judge", lambda client, model, *item: judgment)
    path = tmp_path / "judgments.json"

    found, key = module.judge_all(None, model, [item], path)
    assert key(item) == old_key and found == {old_key: judgment}
    assert path.read_text(encoding="utf-8") == json.dumps({old_key: judgment}, ensure_ascii=False)

    monkeypatch.setattr(module, "judge", lambda *args: pytest.fail("judged a cached answer"))
    assert module.judge_all(None, model, [item], path)[0] == {old_key: judgment}


# --- scripts/regrade_claims.py ---------------------------------------------------------


def test_claim_key(tmp_path):
    module = script("regrade_claims")
    model, user = "solar-pro4", "질문:\n해고\n\n답변:\n30일 전에 예고해야 합니다."
    old_key = hashlib.sha256("|".join([model, module.EXTRACT_SYSTEM, user]).encode()).hexdigest()
    path = tmp_path / "claims.json"

    cache = JsonCache(path, save_every=1)
    claims = module.ask_object(FakeClaude(other='{"claims": ["30일 전 예고"]}'), model, module.EXTRACT_SYSTEM, user, cache, "claims")
    assert claims == ["30일 전 예고"]
    assert path.read_text(encoding="utf-8") == json.dumps({old_key: ["30일 전 예고"]}, ensure_ascii=False)
    again = JsonCache(path, save_every=1)
    assert module.ask_object(no_model(), model, module.EXTRACT_SYSTEM, user, again, "claims") == ["30일 전 예고"]


# --- scripts/independent_answer_key.py -------------------------------------------------


def test_independent_key_cache_key(tmp_path):
    module = script("independent_answer_key")
    model, text = "claude-sonnet-5-5", module.facts_text(SCENARIO)
    old_key = hashlib.sha256("|".join([model, module.WRITE_PROMPT, text]).encode()).hexdigest()
    path = tmp_path / "independent_key.json"

    cache = JsonCache(path)
    data = module.cached(cache, model, module.WRITE_PROMPT, text, lambda prompt, user: '{"actions": [], "wrong": [], "deadlines": []}')
    assert data == {"actions": [], "wrong": [], "deadlines": []}
    cache.save()
    assert path.read_text(encoding="utf-8") == json.dumps({old_key: data}, ensure_ascii=False)
    assert module.cached(JsonCache(path), model, module.WRITE_PROMPT, text, lambda *a: pytest.fail("asked again")) == data
    # A reply that is not a JSON object is not cached.
    assert module.cached(cache, model, module.MATCH_PROMPT, text, lambda *a: "모르겠습니다") is None
    assert len(cache) == 1
