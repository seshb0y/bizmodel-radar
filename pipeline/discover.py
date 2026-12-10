"""Этап 0: система сама находит кандидатов в открытом интернете.

Поиск — кодом (запросы из config.yaml), LLM только вытаскивает из выдачи компании и их модели.
Кандидат без ссылки из выдачи отбрасывается: у каждой модели есть проверяемый источник.
"""
import re
import time

from .common import cached, log
from .search import format_sources

_ID = re.compile(r"[^a-z0-9]+")


def _s(kind, **kw):
    return {"type": kind, **kw}


CANDIDATE = _s("object", properties={
    "name": _s("string"), "model": _s("string"), "customer": _s("string"), "market": _s("string"),
    "revenue": _s("string"), "query": _s("string"), "source_url": _s("string"), "date": _s("string"),
    "cis": _s("boolean"), "quote": _s("string"),
}, required=["name", "model", "customer", "market", "revenue", "query", "source_url", "cis", "quote"])
DISCOVER_SCHEMA = _s("object", properties={"candidates": _s("array", items=CANDIDATE)}, required=["candidates"])


def make_id(name):
    return _ID.sub("-", str(name).lower()).strip("-")[:48] or "x"


def _prompt(chunk):
    return ("Ты аналитик венчурного фонда. Ниже — выдача поиска о стартапах и компаниях. Выпиши каждую реальную "
            "компанию, о которой есть хоть что-то в выдаче, как бизнес-модель.\n"
            "name — название компании; model — одной фразой по-русски, что продаёт и кому; customer — кто платит "
            "(по-русски); market — страна/регион; revenue — как зарабатывает (по-русски, подписка/комиссия/разовая "
            "продажа/проценты и т. п.); query — 3–6 английских слов, описывающих модель без названия компании; "
            "source_url — URL из списка, где компания упомянута; date — дата публикации, если видна; "
            "cis — true, если компания из СНГ или работает только на рынке СНГ; quote — ДОСЛОВНЫЙ кусок заголовка "
            "или текста этого источника (5–20 слов), где названа компания и видно, чем она занимается. Описывай "
            "компанию только по её собственному источнику, не переноси описание из соседних.\n"
            "Не выдумывай компании, которых нет в выдаче. Списки и подборки раскрывай по компаниям.\n\n"
            + format_sources(chunk))


def _norm(text):
    return re.sub(r"\s+", " ", str(text)).strip().lower()


def grounded(c, source):
    """Цитата дословно есть в заголовке/сниппете источника и называет компанию — иначе описание выдумано."""
    if not source:
        return False
    hay = _norm(source["title"] + " " + source["snippet"])
    quote = _norm(c.get("quote", "")).strip(" .…\"'«»")
    first_word = _norm(c["name"]).split(" ")[0]
    return len(quote) >= 15 and quote in hay and first_word in quote


def clean_date(value):
    """«null», «unknown» и даты из будущего — пусто."""
    v = str(value or "").strip()
    rel = re.fullmatch(r"(\d+|an?|one)\s+(hour|day|week|month)s?\s+ago", v.lower())
    if rel:
        n = 1 if not rel.group(1).isdigit() else int(rel.group(1))
        days = n * {"hour": 0, "day": 1, "week": 7, "month": 30}[rel.group(2)]
        return time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
    if v.lower() in ("null", "none", "unknown", "n/a", "-", "—"):
        return ""
    m = re.match(r"(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?", v)
    if m and m.group(0) > time.strftime("%Y-%m-%d")[:len(m.group(0))]:
        return ""
    return v


def discover(cfg, ask_fn, search_fn):
    """Вернуть {"candidates": [...], "dropped": [...]} — кандидаты уже с id, без дублей и СНГ."""
    dc = cfg["discover"]

    def go():
        sources = search_fn(dc["queries"], "discover", "all")
        by_url = {s["url"]: s for s in sources}
        found, dropped, seen = [], [], set()
        size = dc["chunk"]
        for n, start in enumerate(range(0, len(sources), size)):
            r = ask_fn(_prompt(sources[start:start + size]), DISCOVER_SCHEMA, "discover", f"chunk{n}")
            for c in (r or {}).get("candidates", []):
                c = {k: (v.strip() if isinstance(v, str) else v) for k, v in c.items()}
                cid = make_id(c["name"])
                why = ("дубль" if cid in seen else "СНГ" if c["cis"]
                       else "ссылка не из выдачи" if c["source_url"] not in by_url
                       else "описание не подтверждено выдачей" if not grounded(c, by_url[c["source_url"]]) else "")
                if why:
                    dropped.append({"name": c["name"], "why": why})
                    continue
                seen.add(cid)
                found.append({**c, "id": cid, "url": c["source_url"], "date": clean_date(c.get("date"))})
        log("discover", found=len(found), dropped=len(dropped), sources=len(sources))
        return {"candidates": found[:dc["max_models"]], "dropped": dropped} if found else None

    return cached("discover", "all", go)
