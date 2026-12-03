import pytest
import requests
from fastapi.testclient import TestClient

import main
import model_chooser

SYSTEM = {"system": {"cpu_name": "Apple M3 Pro", "total_ram_gb": 36.0, "has_gpu": True, "unified_memory": True, "gpu_vram_gb": 36.0}}


def row(tag, score=80, quality=80, tps=30, fit="good", **kw):
    return {"name": "x/" + str(tag), "ollama_name": tag, "score": score, "score_components": {"quality": quality}, "estimated_tps": tps,
            "fit_level": fit, "runnable": True, "memory_required_gb": 8.0, "memory_available_gb": 30.0, "disk_size_gb": 5.0, **kw}


@pytest.fixture
def chooser(monkeypatch):
    calls = []

    def run(rows, installed=(), system=SYSTEM):
        def fake(path, params=None):
            calls.append((path, params))
            return system if path.endswith("/system") else {"models": rows}
        monkeypatch.setattr(model_chooser, "_llmfit", fake)
        monkeypatch.setattr(main, "list_models", lambda env=None: (list(installed), None))
        with TestClient(main.app) as c:
            return c.get("/api/model-chooser").json()
    run.calls = calls
    return run


def by_label(r):
    return {p["label"]: p for p in r["picks"]}


def test_pick_rules_and_distinct(chooser):
    r = chooser([row("a:1", score=90, quality=75, tps=10), row("b:1", score=70, quality=95, tps=20), row("c:1", score=60, quality=72, tps=90), row("d:1", score=50, quality=40, tps=500)])
    p = by_label(r)
    assert (p["Balanced"]["tag"], p["Best quality"]["tag"], p["Fastest"]["tag"]) == ("a:1", "b:1", "c:1")  # d is fastest but under the quality floor
    assert [x["label"] for x in r["picks"]] == ["Best quality", "Balanced", "Fastest"]
    assert r["hardware"]["name"] == "Apple M3 Pro" and r["hardware"]["memory_gb"] == 36.0


def test_collision_takes_next_best_and_fewer_than_three(chooser):
    r = chooser([row("a:1", score=90, quality=95, tps=50), row("b:1", score=80, quality=90, tps=40)])
    p = by_label(r)
    assert p["Balanced"]["tag"] == "a:1" and p["Best quality"]["tag"] == "b:1" and "Fastest" not in p
    assert chooser([])["picks"] == []


def test_only_ollama_tagged_runnable_good_models(chooser):
    r = chooser([row(None, score=99), row("tight:1", score=98, fit="marginal"), row("no:1", score=97, runnable=False), row("ok:1", score=50)])
    assert [p["tag"] for p in r["picks"]] == ["ok:1"]


def test_asks_llmfit_with_context_cap(chooser, monkeypatch):
    monkeypatch.setitem(main.os.environ, "LLM_NUM_CTX", "8192")
    chooser([row("a:1")])
    assert ("/api/v1/models", {"limit": 1000, "min_fit": "good", "max_context": 8192}) in chooser.calls


def test_timeout_flag_and_seconds(chooser, monkeypatch):
    monkeypatch.setitem(main.os.environ, "LLM_TIMEOUT_S", "60")
    p = by_label(chooser([row("slow:1", score=90, quality=90, tps=1)]))["Balanced"]
    assert p["over_timeout"] and p["seconds_per_posting"] > 60
    p = by_label(chooser([row("fast:1", tps=100)]))["Balanced"]
    assert not p["over_timeout"] and 0 < p["seconds_per_posting"] < 60


def test_installed_flag(chooser):
    r = chooser([row("a:7b", score=90), row("b", score=80, quality=99)], installed=["a:7b", "b:latest"])
    assert all(p["installed"] for p in r["picks"])
    assert not chooser([row("a:7b")], installed=["a:3b"])["picks"][0]["installed"]


def test_figures_on_each_pick(chooser):
    p = chooser([row("a:1")])["picks"][0]
    assert p["memory_needed_gb"] == 8.0 and p["memory_available_gb"] == 30.0 and p["tokens_per_second"] == 30 and p["download_gb"] == 5.0
    assert chooser([row("a:1")])["tokens_needed"] > 0


def test_unreachable_gives_hint_and_no_picks(monkeypatch):
    def down(path, params=None):
        raise requests.ConnectionError("refused")
    monkeypatch.setattr(model_chooser, "_llmfit", down)
    with TestClient(main.app) as c:
        r = c.get("/api/model-chooser").json()
    assert r["picks"] == [] and "brew install llmfit" in r["hint"] and "llmfit serve" in r["hint"]


def test_rows_with_missing_numbers_are_skipped(chooser):
    r = chooser([row("nulltps:1", tps=None), {"ollama_name": "bare:1", "fit_level": "good"}, row("ok:1")])
    assert [p["tag"] for p in r["picks"]] == ["ok:1"]
