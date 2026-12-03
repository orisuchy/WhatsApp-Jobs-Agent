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
    return {label: p for p in r["picks"] for label in p["labels"]}


def labels(r):
    return [p["labels"] for p in r["picks"]]


def test_pick_rules_and_distinct(chooser):
    r = chooser([row("a:1", score=90, quality=75, tps=10), row("b:1", score=70, quality=95, tps=20), row("c:1", score=60, quality=72, tps=90), row("d:1", score=50, quality=40, tps=500)])
    p = by_label(r)
    assert (p["Balanced"]["tag"], p["Best quality"]["tag"], p["Fastest"]["tag"]) == ("a:1", "b:1", "c:1")  # d is fastest but under the quality floor
    assert labels(r) == [["Best quality"], ["Balanced"], ["Fastest"]]
    assert r["hardware"]["name"] == "Apple M3 Pro" and r["hardware"]["memory_gb"] == 36.0


def test_one_model_winning_several_rules_is_shown_once_and_the_rest_filled(chooser):
    r = chooser([row("a:1", score=90, quality=95, tps=50), row("b:1", score=80, quality=90, tps=40), row("c:1", score=70, quality=10, tps=500)])
    assert [(p["tag"], p["labels"]) for p in r["picks"]] == [("a:1", ["Best quality", "Balanced", "Fastest"]), ("b:1", ["Also good"]), ("c:1", ["Also good"])]
    assert len(chooser([row("a:1", score=90, quality=95, tps=50), row("b:1", score=80)])["picks"]) == 2  # fewer than three exist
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


@pytest.fixture
def manual(monkeypatch):
    seen = []

    def fake_binary(ram, gpu, ctx):
        seen.append((ram, gpu, ctx))
        return {"models": [row("a:1", score=90), row("b:1", score=80, quality=95)]}
    monkeypatch.setattr(model_chooser, "_llmfit_binary", fake_binary)
    monkeypatch.setattr(main, "list_models", lambda env=None: ([], None))

    def get(q):
        with TestClient(main.app) as c:
            return c.get("/api/model-chooser" + q)
    get.seen = seen
    return get

def test_manual_passes_numbers_and_returns_same_shape(manual, monkeypatch):
    monkeypatch.setitem(main.os.environ, "LLM_NUM_CTX", "8192")
    r = manual("?ram_gb=16&gpu_gb=8").json()
    assert manual.seen == [(16.0, 8.0, 8192)]
    assert [(p["tag"], p["labels"]) for p in r["picks"]] == [("b:1", ["Best quality"]), ("a:1", ["Balanced", "Fastest"])] and r["mode"] == "local" and r["tokens_needed"] > 0
    assert r["hardware"]["memory_gb"] == 8.0 and not r["hardware"]["unified"]
    assert manual("?ram_gb=16").json()["hardware"]["unified"] and manual.seen[-1][1] is None

@pytest.mark.parametrize("q", ["?ram_gb=0", "?ram_gb=-4", "?ram_gb=999999", "?ram_gb=16&gpu_gb=0", "?ram_gb=16&gpu_gb=99999", "?ram_gb=nan", "?ram_gb=abc"])
def test_manual_rejects_bad_numbers(manual, q):
    assert manual(q).status_code in (400, 422) and not manual.seen

def test_binary_command_is_an_argument_list(monkeypatch):
    got = {}
    def fake_run(cmd, **kw):
        got["cmd"], got["kw"] = cmd, kw
        return type("R", (), {"stdout": '{"models": []}'})()
    monkeypatch.setattr(model_chooser.subprocess, "run", fake_run)
    model_chooser._llmfit_binary(16, 8, 8192)
    c = got["cmd"]
    assert isinstance(c, list) and not got["kw"].get("shell")
    assert c[c.index("--ram") + 1] == "16G" and c[c.index("--memory") + 1] == "8G" and c[c.index("--max-context") + 1] == "8192"

@pytest.mark.parametrize("exc", [FileNotFoundError("no binary"), model_chooser.subprocess.CalledProcessError(1, "llmfit"), ValueError("bad json")])
def test_manual_binary_failure_is_a_plain_message(manual, monkeypatch, exc):
    def boom(*a):
        raise exc
    monkeypatch.setattr(model_chooser, "_llmfit_binary", boom)
    r = manual("?ram_gb=16").json()
    assert r["picks"] == [] and r["hint"] and "Traceback" not in r["hint"]


# --- paid picks ---
def orm(id, index=50, pp="0.000001", cp="0.000004", ctx=128000, **kw):
    bench = {"artificial_analysis": {"intelligence_index": index}} if index is not None else {}
    return {"id": id, "pricing": {"prompt": pp, "completion": cp}, "context_length": ctx, "benchmarks": bench, **kw}


@pytest.fixture
def paid(monkeypatch):
    monkeypatch.setattr(model_chooser, "_price_cache", {"at": 0.0, "models": None})
    monkeypatch.setitem(main.os.environ, "LLM_PROVIDER", "openai")
    calls = []

    def run(catalog, offered, error=None, base=None, fresh=True):
        if fresh:
            monkeypatch.setattr(model_chooser, "_price_cache", {"at": 0.0, "models": None})
        class R:
            def raise_for_status(self): pass
            def json(self): return {"data": catalog}
        def get(url, **kw):
            calls.append(url)
            if catalog is None:
                raise requests.ConnectionError("down")
            return R()
        monkeypatch.setattr(model_chooser.requests, "get", get)
        monkeypatch.setattr(main, "list_models", lambda env=None: (list(offered), error))
        if base:
            monkeypatch.setitem(main.os.environ, "LLM_BASE_URL", base)
        with TestClient(main.app) as c:
            return c.get("/api/model-chooser").json()
    run.calls = calls
    return run


def test_cost_arithmetic_and_figures(paid):
    needed = main.context_report()["needed"]
    r = paid([orm("acme/m1", index=60, pp="0.000002", cp="0.00001", ctx=200000)], ["m1"])
    p = r["picks"][0]
    assert p["cost_per_1000"] == pytest.approx(1000 * ((needed - 500) * 2e-6 + 500 * 1e-5), abs=1e-3)
    assert (p["quality"], p["context"], p["model"]) == (60, 200000, "m1") and r["tokens_needed"] == needed and r["reply_tokens"] == 500


def test_pick_rules_floor_free_and_distinct(paid):
    cat = [orm("a/big", 80, "0.00001", "0.00003"), orm("a/mid", 50, "0.000001", "0.000004"), orm("a/cheap", 35, "0.0000001", "0.0000004"),
           orm("a/dumb", 10, "0", "0"), orm("a/free", 40, "0", "0")]
    p = {l: x["model"] for x in paid(cat, ["big", "mid", "cheap", "dumb", "free"])["picks"] for l in x["labels"]}
    assert p == {"Best value": "cheap", "Cheapest good enough": "free", "Best quality": "big"}  # free qualifies for cheapest; dumb is under the floor
    r = paid([orm("a/only", 60)], ["only"])
    assert labels(r) == [["Best value", "Cheapest good enough", "Best quality"]]


def test_matching_by_part_after_slash_and_openrouter_exact(paid):
    cat = [orm("openai/gpt-x", 60), orm("vendor/gpt-x", 20)]
    assert [x["model"] for x in paid(cat, ["gpt-x"])["picks"]][0] == "gpt-x"
    r = paid(cat, ["openai/gpt-x"], base="https://openrouter.ai/api/v1")
    assert r["picks"][0]["model"] == "openai/gpt-x"
    assert paid(cat, ["gpt-x"], base="https://openrouter.ai/api/v1")["picks"] == []


def test_dropped_models(paid):
    cat = [orm("a/router", 99, "-1", "-1"), orm("a/noindex", None), orm("a/small", 99, ctx=1000), orm("a/m:batch", 99), orm("a/ok", 40)]
    r = paid(cat, ["router", "noindex", "small", "m:batch", "ok"])
    assert [p["model"] for p in r["picks"]] == ["ok"]


def test_elsewhere_present_and_absent(paid):
    mine = orm("a/mine", 60, "0.000004", "0.000016")
    cat = [mine, orm("b/rival", 65, "0.000001", "0.000004"), orm("b/rival2", 61, "0.0000005", "0.000002"), orm("b/weak", 59, "0.0000001", "0.0000001"), orm("b/pricey", 70, "0.000003", "0.000012")]
    e = paid(cat, ["mine"])["elsewhere"]
    assert e["model"] == "b/rival2" and e["quality"] == 61
    assert paid([mine, orm("b/pricey", 70, "0.000003", "0.000012")], ["mine"])["elsewhere"] is None


def test_plain_messages(paid):
    assert "price list" in paid(None, ["m"])["hint"] and paid(None, ["m"])["picks"] == []
    assert "Couldn't list" in paid([orm("a/m")], [], error="Couldn't list models from http://x: boom")["hint"]
    r = paid([orm("a/m")], ["unrelated"])
    assert r["picks"] == [] and "nothing to compare" in r["hint"]


def test_price_list_is_cached(paid):
    paid([orm("a/m", 60)], ["m"])
    paid([orm("a/m", 60)], ["m"], fresh=False)
    assert len(paid.calls) == 1


def test_elsewhere_skips_same_model_under_another_vendor(paid):
    cat = [orm("a/mine", 60, "0.000004", "0.000016"), orm("z/mine", 70, "0.00000001", "0.00000001")]
    assert paid(cat, ["mine"])["elsewhere"] is None  # z/mine is "mine" under another vendor: not elsewhere
    assert paid(cat + [orm("b/other", 70, "0.00000001", "0.00000001")], ["mine"])["elsewhere"]["model"] == "b/other"


def test_cheapest_label_is_never_dearer_than_best_value(paid):
    cat = [orm("a/sonnet", 60, "0.000003", "0.000015"), orm("a/haiku", 50, "0.0000002", "0.000001"), orm("a/old", 31, "0.000001", "0.000004"), orm("a/old2", 32, "0.000002", "0.000008")]
    r = paid(cat, ["sonnet", "haiku", "old", "old2"])
    assert [(p["model"], p["labels"]) for p in r["picks"]] == [("haiku", ["Best value", "Cheapest good enough"]), ("sonnet", ["Best quality"]), ("old", ["Also good"])]


# --- provider ids spelled differently from OpenRouter's ---
def test_provider_spellings_match_and_keep_the_providers_own_id(paid):
    cat = [orm("anthropic/claude-haiku-5.5", 50, "0.0000002", "0.000001", canonical_slug="anthropic/claude-haiku-5.5-20261007"),
           orm("openai/gpt-4o", 60, "0.000003", "0.000012"),
           orm("google/gemini-x", 40, "0.000001", "0.000004")]
    r = paid(cat, ["claude-haiku-5-5", "models/gemini-x", "gpt-4o-2024-07-18"])
    assert {p["model"] for p in r["picks"]} == {"claude-haiku-5-5", "models/gemini-x", "gpt-4o-2024-07-18"}
    assert {p["model"] for p in paid(cat, ["claude-haiku-5-5-20261007"])["picks"]} == {"claude-haiku-5-5-20261007"}


def test_near_miss_does_not_match(paid):
    cat = [orm("a/gpt-x", 60)]
    assert paid(cat, ["gpt-x-mini"])["picks"] == []


def test_exact_beats_normalised_and_shortest_alias_wins(paid):
    cat = [orm("a/m-1", 60, "0.000001", "0.000001"), orm("b/m.1", 40, "0.000002", "0.000002")]
    assert [p["model"] for p in paid(cat, ["m-1"])["picks"]] == ["m-1"]  # exact "m-1" is a/m-1; b/m.1 only matches by normalising
    cat = [orm("a/m-1", 60)]
    assert [p["model"] for p in paid(cat, ["m-1-20261007", "m-1"])["picks"]] == ["m-1"]


def test_elsewhere_ignores_provider_models_under_other_spelling(paid):
    cat = [orm("a/mine-1.5", 60, "0.000004", "0.000016"), orm("z/mine-1.5-20261007", 70, "0.00000001", "0.00000001")]
    assert paid(cat, ["mine-1-5"])["elsewhere"] is None


# --- Manual: the computer type decides the flags ---
@pytest.mark.parametrize("q, seen, unified", [
    ("?ram_gb=36&gpu_gb=36&unified=true", (36.0, 36.0, 16384), True),
    ("?ram_gb=16&gpu_gb=8", (16.0, 8.0, 16384), False),
    ("?ram_gb=16", (16.0, None, 16384), True),
])
def test_computer_type_sends_the_right_numbers(manual, monkeypatch, q, seen, unified):
    monkeypatch.delenv("LLM_NUM_CTX", raising=False)
    r = manual(q).json()
    assert manual.seen == [seen] and r["hardware"]["unified"] is unified


def test_mac_without_gpu_number_still_passes_ram_as_gpu_memory(manual, monkeypatch):
    monkeypatch.delenv("LLM_NUM_CTX", raising=False)
    manual("?ram_gb=36&unified=true")
    assert manual.seen == [(36.0, 36.0, 16384)]


def test_different_version_stamps_stay_different_models(paid):
    assert paid([orm("a/gpt-x-0613", 60)], ["gpt-x-1106"])["picks"] == []
