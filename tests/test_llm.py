import json

from pipeline import llm
from tests.conftest import read_log

NO_SLEEP = lambda s: None


def test_falls_back_to_next_provider_after_retries(tmp_env):
    calls = []

    def bad(p, s):
        calls.append("bad")
        raise RuntimeError("503")

    def good(p, s):
        calls.append("good")
        return '{"x": 1}'

    r = llm.ask("промпт", {"required": ["x"]}, [("a", bad), ("b", good)], [1, 1], "critic", "m1", sleep=NO_SLEEP)
    assert r["x"] == 1 and r["_provider"] == "b"
    assert calls == ["bad", "bad", "bad", "good"]


def test_all_providers_fail_returns_none_and_logs_failure(tmp_env):
    def bad(p, s):
        raise RuntimeError("429")

    assert llm.ask("p", {}, [("a", bad), ("b", bad)], [1], "critic", "m1", sleep=NO_SLEEP) is None
    events = [e["event"] for e in read_log(tmp_env)]
    assert events[-1] == "llm_failed" and events.count("llm_error") == 4


def test_invalid_json_and_missing_fields_are_retried(tmp_env):
    answers = iter(["не json", '{"y": 2}', '{"x": 3}'])
    r = llm.ask("p", {"required": ["x"]}, [("a", lambda p, s: next(answers))], [1, 1], "st", "m1", sleep=NO_SLEEP)
    assert r["x"] == 3


def test_full_input_and_sha_logged(tmp_env):
    llm.ask("вход агента", {}, [("a", lambda p, s: "{}")], [], "verify", "m1", sleep=NO_SLEEP)
    first = read_log(tmp_env)[0]
    assert first["event"] == "llm_input" and first["prompt"] == "вход агента" and len(first["sha256"]) == 64


def test_error_log_scrubs_api_keys(tmp_env):
    from tests.conftest import read_log

    def boom(prompt, schema):
        raise RuntimeError("403 https://x/v1?key=AIzaSyFAKEFAKEFAKEFAKEFAKE123 gsk_" + "a" * 25)

    llm.ask("p", {}, [("p1", boom)], [], "critic", "m1")
    err = [e for e in read_log(tmp_env) if e["event"] == "llm_error"][0]
    assert "AIza" not in err["error"] and "gsk_" not in err["error"] and "[скрыто]" in err["error"]


from pipeline import stages  # noqa: E402

_P = {"source_url": "", "date": "", "method": "суждение модели", "confidence": "низкая"}


def _score_answer(**over):
    crit = {"score": 3, "rationale": "r", **_P}
    d = {"summary": "s", "payment": "p", "revenue_format": "подписка", "failure_point": "f", "test_plan": ["a"], "test_cost": "$1", "test_weeks": 4,
         "scores": {k: dict(crit) for k in ("mvp_speed", "niche")}}
    d.update(over)
    return d


def test_validate_accepts_correct_answer():
    schema = stages.score_schema(["mvp_speed", "niche"])
    assert llm.validate(_score_answer(), schema) == []


def test_validate_rejects_nested_and_typed_garbage():
    schema = stages.score_schema(["mvp_speed", "niche"])
    no_niche = _score_answer()
    del no_niche["scores"]["niche"]
    assert llm.validate(no_niche, schema)
    assert llm.validate(_score_answer(test_weeks=True), schema)  # bool не integer
    assert llm.validate(_score_answer(test_plan="строка"), schema)
    bad_enum = _score_answer()
    bad_enum["scores"]["niche"]["method"] = "левый"
    assert llm.validate(bad_enum, schema)
    assert llm.validate({"criteria": "нет", "analog": {}}, stages.FILTER_SCHEMA)
    assert llm.validate({"claims": ["строка"]}, stages.CRITIC_SCHEMA)


def test_ask_rejects_invalid_nested_and_retries(tmp_env):
    answers = iter(['{"claims": ["строка"]}', json.dumps({"claims": [{"claim": "c", "severity": 3, **_P}]})])
    r = llm.ask("p", stages.CRITIC_SCHEMA, [("a", lambda p, s: next(answers))], [1], "critic", "m1", sleep=NO_SLEEP)
    assert r["claims"][0]["claim"] == "c"


def test_scrub_replaces_env_values_and_auth_forms(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "gem-secret-value-1")
    monkeypatch.setenv("GROQ_API_KEY", "short")  # < 8 — не заменяется
    text = "k=gem-secret-value-1 short; AUTHORIZATION: Bearer tok123; api_key=zzz; Api-Key: yyy"
    out = llm._scrub(text)
    for leak in ("gem-secret-value-1", "tok123", "zzz", "yyy"):
        assert leak not in out
    assert "short" in out
