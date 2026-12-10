"""Точка входа: python run.py"""
import os
import sys

from dotenv import load_dotenv

from pipeline import common
from pipeline.discover import discover
from pipeline.evaluate import safe_evaluate
from pipeline.llm import ask, make_providers
from pipeline.render import render
from pipeline.search import search


def main():
    load_dotenv(common.ROOT / ".env")
    missing = [k for k in ("GEMINI_API_KEY", "GROQ_API_KEY") if not os.environ.get(k)]
    if missing:
        sys.exit(f"Нет ключей в .env: {', '.join(missing)}. Скопируйте .env.example в .env и заполните.")
    cfg = common.load_yaml(common.ROOT / "config.yaml")
    providers = make_providers(cfg)

    def ask_fn(prompt, schema, stage, item_id):
        return ask(prompt, schema, providers, cfg["retry_delays"], stage, item_id)

    def search_fn(queries, stage, item_id):
        n = cfg["discover"]["results"] if stage == "discover" else cfg["search"]["results"]
        return search(queries, n, stage, item_id)

    dropped = []
    if "--render" in sys.argv:  # только перерисовать отчёт из готовых результатов, без сети и ИИ
        found = common.load_yaml(common.OUT / "discover" / "all.json")
        results = [safe_evaluate(m, cfg, lambda *a: None, lambda *a: []) for m in found["candidates"]]
        sys.exit(print(f"Отчёт: {render(results, cfg, found['dropped'])}"))
    if "--manual" in sys.argv:  # запасной путь: ручной список, если поиск недоступен
        models = common.load_yaml(common.ROOT / "data" / "models.yaml")
    else:
        print("Ищу кандидатов в интернете...", flush=True)
        found = discover(cfg, ask_fn, search_fn)
        if not found:
            sys.exit("Поиск не дал кандидатов (нет сети или LLM недоступна). Запасной путь: python run.py --manual")
        models, dropped = found["candidates"], found["dropped"]
        print(f"Найдено {len(models)}, отброшено при поиске {len(found['dropped'])} (дубли, СНГ, без ссылки).")

    common.log("run_start", models=len(models), providers=[p["model"] for p in cfg["providers"]])
    results = []
    for i, m in enumerate(models, 1):
        print(f"[{i}/{len(models)}] {m['name']}...", flush=True)
        results.append(safe_evaluate(m, cfg, ask_fn, search_fn))
    path = render(results, cfg, dropped)
    counts = {s: sum(r["status"] == s for r in results) for s in ("scored", "rejected", "unverified")}
    common.log("run_end", **counts)
    print(f"Всего {len(models)}: оценено {counts['scored']}, отсеяно {counts['rejected']}, "
          f"не проверено {counts['unverified']}. Отчёт: {path}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
