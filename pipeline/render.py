"""Один HTML-файл: рейтинг + сравнение карточек колонками + отсев."""
import time
from collections import Counter

from jinja2 import Environment, FileSystemLoader

from . import common
from .discover import clean_date


def render(results, cfg, dropped=()):
    # autoescape=True явно: тексты от LLM и поиска — недоверенный ввод; select_autoescape() не экранирует .j2
    env = Environment(loader=FileSystemLoader(common.ROOT / "pipeline" / "templates"), autoescape=True)
    env.filters["date"] = clean_date
    rejected = [r for r in results if r["status"] == "rejected"]
    reject_counts = Counter(k for r in rejected for k in r["filter"].get("failed_all") or [r["filter"]["failed_criterion"]])
    crit_names = {c["id"]: c.get("short", c["id"]) for c in cfg["filter_criteria"]}
    scored = sorted((r for r in results if r["status"] == "scored"), key=lambda r: -r["total"])
    html = env.get_template("report.html.j2").render(
        scored=scored,
        rejected=rejected, crit_names=crit_names,
        reject_counts=[(k, reject_counts[k]) for k in crit_names if reject_counts[k]],
        dropped=Counter(d["why"] for d in dropped).most_common(),
        unverified=[r for r in results if r["status"] == "unverified"],
        total_count=len(results), cfg=cfg, generated=time.strftime("%d.%m.%Y %H:%M"),
    )
    path = common.OUT / "report.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")
    return path
