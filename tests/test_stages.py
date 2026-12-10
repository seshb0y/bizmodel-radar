from pipeline import common, stages
from tests.conftest import read_log

CFG = common.load_yaml(common.ROOT / "config.yaml")
M = {"id": "m1", "name": "Acme", "url": "u", "model": "модель", "market": "США", "revenue": "подписка", "query": "acme"}
SRC = [{"url": "https://real.com", "title": "t", "snippet": "s"}]
fake_search = lambda qs, st, i: SRC


def test_rejection_logged_with_criterion(tmp_env):
    answer = {"criteria": [{"id": c["id"], "passed": c["id"] != "no_balance",
                            "note": "выдаёт кредиты" if c["id"] == "no_balance" else "ок",
                            "source_url": "https://real.com", "method": "первоисточник", "confidence": "высокая"}
                           for c in CFG["filter_criteria"]],
              "analog": {"name": "X", "valuation": "$1B", "source_url": "https://real.com", "date": "", "method": "первоисточник", "confidence": "высокая"}}
    r = stages.run_filter(M, CFG, lambda *a: dict(answer), fake_search)
    assert r["passed"] is False
    rej = [e for e in read_log(tmp_env) if e["event"] == "rejected"]
    assert len(rej) == 1 and rej[0]["criterion"] == "no_balance" and rej[0]["reason"] == "выдаёт кредиты"


def test_critic_cached_and_url_enforced(tmp_env):
    calls = []

    def fake_ask(prompt, schema, stage, item):
        calls.append(stage)
        return {"claims": [{"claim": "c", "severity": 4, "source_url": "https://fake.com", "date": "", "method": "первоисточник", "confidence": "высокая"}]}

    r1 = stages.run_critic(M, CFG, fake_ask, fake_search)
    r2 = stages.run_critic(M, CFG, fake_ask, fake_search)
    assert calls == ["critic"] and r1 == r2
    assert r1["claims"][0]["method"] == "суждение модели"


def test_verifier_sees_only_claim_and_source_url(tmp_env):
    critic = {"claims": [
        {"claim": f"утверждение {i}", "severity": i, "source_url": "https://real.com", "date": "2020",
         "method": "СЕКРЕТ_МЕТОД", "confidence": "СЕКРЕТ_УВЕРЕННОСТЬ", "_provider": "СЕКРЕТ_ПРОВАЙДЕР"}
        for i in range(1, 6)]}
    claims = stages.verifier_input(critic, 3)
    assert all(set(c) == {"claim", "source_url"} for c in claims)
    assert [c["claim"] for c in claims] == ["утверждение 5", "утверждение 4", "утверждение 3"]

    seen = {}

    def fake_ask(prompt, schema, stage, item):
        if stage == "verify_queries":
            seen["queries_prompt"] = prompt
            return {"queries": ["q5", "q4", "q3"]}
        seen["prompt"] = prompt
        return {"results": [{"claim_index": 0, "status": "подтверждено", "evidence": "e", "conflict_value": "",
                             "source_url": "https://real.com", "date": "", "method": "первоисточник", "confidence": "высокая"}]}

    stages.run_verifier("m1", claims, CFG, fake_ask, fake_search)
    assert "утверждение 5" in seen["prompt"]
    for secret in ("СЕКРЕТ", "severity", "2020", "утверждение 1"):
        assert secret not in seen["prompt"]
    assert "утверждение 5" in seen["queries_prompt"]
    for secret in ("СЕКРЕТ", "severity", "2020", "утверждение 1", "https://real.com"):
        assert secret not in seen["queries_prompt"]


def _verify_claims():
    return [{"claim": "а" * 150, "source_url": ""}, {"claim": "второе утверждение", "source_url": ""}]


def _verify_ask(queries_answer):
    def ask(prompt, schema, stage, item):
        if stage == "verify_queries":
            return queries_answer
        return {"results": []}
    return ask


def test_verifier_searches_by_english_queries(tmp_env):
    searched = []
    search = lambda qs, st, i: searched.append((list(qs), st)) or SRC
    answer = {"queries": ["x" * 200, "english query two", "лишний"]}
    stages.run_verifier("m1", _verify_claims(), CFG, _verify_ask(answer), search)
    assert searched == [(["x" * 100, "english query two"], "verify")]


def test_verifier_falls_back_to_claim_text_when_queries_missing(tmp_env):
    searched = []
    search = lambda qs, st, i: searched.append(list(qs)) or SRC
    claims = _verify_claims()
    stages.run_verifier("m1", claims, CFG, _verify_ask(None), search)
    assert searched == [[c["claim"][:100] for c in claims]]


def test_score_schema_built_from_config_keys():
    schema = stages.score_schema(CFG["llm_criteria"].keys())
    assert set(schema["properties"]["scores"]["properties"]) == set(CFG["llm_criteria"])


def test_criteria_texts_not_hardcoded_in_code():
    code = "".join(p.read_text(encoding="utf-8") for p in (common.ROOT / "pipeline").glob("*.py"))
    for text in [*CFG["llm_criteria"].values(), *(c["text"] for c in CFG["filter_criteria"])]:
        assert text not in code


def test_verifier_input_sorts_by_coerced_severity():
    critic = {"claims": [{"claim": "a", "severity": "abc"}, {"claim": "b", "severity": "3"}, {"claim": "c", "severity": 1}]}
    assert [c["claim"] for c in stages.verifier_input(critic, 2)] == ["a", "b"]  # мусор = 5, проверяем в первую очередь


def test_missing_criterion_answer_fails_model():
    crit = CFG["filter_criteria"]
    answers = [{"id": c["id"], "passed": True, "note": "ок"} for c in crit[:-1]]
    r = stages.judge_criteria(answers, crit)
    assert r["passed"] is False and r["failed_criterion"] == crit[-1]["id"]
    assert r["criteria"][-1]["method"] == "нужен человек" and len(r["criteria"]) == len(crit)


def test_all_failed_criteria_listed_in_order():
    crit = CFG["filter_criteria"]
    answers = [{"id": c["id"], "passed": i % 2 == 0, "note": str(i)} for i, c in enumerate(crit)]
    r = stages.judge_criteria(list(reversed(answers)), crit)
    assert r["failed_all"] == [crit[1]["id"], crit[3]["id"]] and r["reason"] == "1"


def test_string_true_is_not_pass():
    crit = CFG["filter_criteria"]
    answers = [{"id": c["id"], "passed": "true", "note": ""} for c in crit]
    assert stages.judge_criteria(answers, crit)["passed"] is False
