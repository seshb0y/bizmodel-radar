from pipeline import common, discover

CFG = common.load_yaml(common.ROOT / "config.yaml")
SRC = [{"url": f"https://s{i}.com", "title": "News", "snippet": "Acme Inc raises $50M for payroll software. Beta launches SaaS for dentists. Yandex expands. Ghost does things"} for i in range(3)]


def cand(name, url="https://s0.com", cis=False):
    return {"name": name, "model": "м", "customer": "SMB", "market": "США", "revenue": "подписка",
            "query": "q", "source_url": url, "date": "", "cis": cis, "quote": QUOTES.get(name, "")}


QUOTES = {"Acme Inc": "Acme Inc raises $50M for payroll software", "acme inc.": "Acme Inc raises $50M for payroll software",
          "Beta": "Beta launches SaaS for dentists", "Yandex": "Yandex expands. Ghost", "Ghost": "Ghost does things"}


def test_dedup_cis_and_fake_url_dropped(tmp_env):
    answer = {"candidates": [cand("Acme Inc"), cand("acme inc."), cand("Yandex", cis=True),
                             cand("Ghost", url="https://fake.com"), cand("Beta")]}
    r = discover.discover(CFG, lambda *a: answer, lambda qs, st, i: SRC)
    assert [c["id"] for c in r["candidates"]] == ["acme-inc", "beta"]
    assert {d["why"] for d in r["dropped"]} == {"дубль", "СНГ", "ссылка не из выдачи"}
    assert r["candidates"][0]["url"] == "https://s0.com"


def test_nothing_found_not_cached(tmp_env):
    assert discover.discover(CFG, lambda *a: None, lambda qs, st, i: SRC) is None
    assert not (common.OUT / "discover").exists()


def test_ids_are_cache_safe():
    for name in ("Ünïcode ✨ Co", "a/../../b", "x" * 200, "!!!"):
        assert common.re.fullmatch(r"[a-z0-9-]{1,64}", discover.make_id(name))


def test_ungrounded_description_dropped(tmp_env):
    bad = [cand("Flourish"), {**cand("Beta"), "quote": "Beta launches Shopify apps"}]
    bad[0]["quote"] = "Acme Inc raises $50M for payroll software"   # чужая цитата
    r = discover.discover(CFG, lambda *a: {"candidates": bad}, lambda qs, st, i: SRC)
    assert r is None or not r["candidates"]


def test_clean_date():
    assert discover.clean_date("null") == "" and discover.clean_date("2999-01-01") == ""
    assert discover.clean_date("2025-03-01") == "2025-03-01" and discover.clean_date("март 2025") == "март 2025"


def test_relative_date_becomes_absolute():
    import time
    assert discover.clean_date("5 days ago") == time.strftime("%Y-%m-%d", time.localtime(time.time() - 5 * 86400))
    assert discover.clean_date("an hour ago") == time.strftime("%Y-%m-%d")
