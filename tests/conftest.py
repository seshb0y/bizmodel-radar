import json

import pytest

from pipeline import common


@pytest.fixture
def tmp_env(tmp_path, monkeypatch):
    """Перенаправляет out/ и лог во временную папку."""
    monkeypatch.setattr(common, "OUT", tmp_path / "out")
    monkeypatch.setattr(common, "LOG_PATH", tmp_path / "logs" / "run.jsonl")
    return tmp_path


def read_log(tmp_path):
    path = tmp_path / "logs" / "run.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.fixture(autouse=True)
def no_search_pause(monkeypatch):
    from pipeline import search
    monkeypatch.setattr(search.time, "sleep", lambda s: None)
