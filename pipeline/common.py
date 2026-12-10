"""Общие утилиты: пути, YAML, лог событий, кэш этапов."""
import json
import re
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "result"
LOG_PATH = ROOT / "result" / "log.jsonl"


def load_yaml(path):
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def log(event, **fields):
    """Одна строка JSON на событие — это и есть след для проверяющего."""
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    record = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": event, **fields}
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def cached(stage, item_id, fn):
    """Если результат этапа уже на диске — вернуть его без вызова fn. None не кэшируется."""
    for key in (stage, item_id):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(key)):
            raise ValueError(f"недопустимый ключ кэша: {key!r}")
    path = OUT / stage / f"{item_id}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    result = fn()
    if result is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result
