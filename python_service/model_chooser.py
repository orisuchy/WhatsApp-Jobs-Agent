"""Model chooser: recommend local Ollama models for this computer, using the host's llmfit server."""
import json
import os
import re
import subprocess
import time
from typing import Callable

import requests

DEFAULT_LLMFIT_URL = "http://host.docker.internal:8787"
QUALITY_FLOOR = 70       # "Fastest" only considers models at or above this llmfit quality score (0-100)
PREFILL_SPEEDUP = 10     # ponytail: rough guess, reading the prompt is ~10x faster than writing the reply; replace with llmfit's prefill_tps if it proves too coarse
PRICE_LIST_URL = "https://openrouter.ai/api/v1/models"
PRICE_CACHE_S = 24 * 3600
PAID_QUALITY_FLOOR = 30  # Artificial Analysis intelligence index (0-100): "good enough" for scoring a job posting, an adjustable guess
MAX_GB = 4096            # upper bound for manually entered memory
MANUAL_HINT = "Could not work out suggestions from the numbers you entered. Check them and try again."
HINT = "Job Agent could not reach llmfit on your computer. Install it with `brew install llmfit`, then start it with `llmfit serve` and click Help me choose again."


def _llmfit(path: str, params: dict | None = None) -> dict:
    base = (os.environ.get("LLMFIT_URL") or DEFAULT_LLMFIT_URL).rstrip("/")
    r = requests.get(base + path, params=params, timeout=10)
    r.raise_for_status()
    return r.json()


def _is_installed(tag: str, installed: list[str]) -> bool:
    return tag in installed or (":" not in tag and f"{tag}:latest" in installed)


def _choose(rules: list[tuple[str, list[dict], Callable]], fill_pool: list[dict], fill_key: Callable, ident: str, n: int = 3) -> list[tuple[list[str], dict]]:
    """Each label goes to the model that truly wins its rule. A model winning several rules appears once with all its labels
    (in rule order); if fewer than n models result, the next best by fill_key are added as 'Also good'."""
    groups: list[tuple[list[str], dict]] = []
    for label, pool, key in rules:
        if not pool:
            continue
        best = max(pool, key=key)
        for labels, m in groups:
            if m[ident] == best[ident]:
                labels.append(label)
                break
        else:
            groups.append(([label], best))
    taken = {m[ident] for _, m in groups}
    for m in sorted((m for m in fill_pool if m[ident] not in taken), key=fill_key, reverse=True)[:max(0, n - len(groups))]:
        groups.append((["Also good"], m))
    return groups

def _llmfit_binary(ram_gb: float, gpu_gb: float | None, num_ctx: int) -> dict:
    """Run the bundled llmfit with the user's numbers. Arguments only, never a shell."""
    cmd = [os.environ.get("LLMFIT_BIN") or "llmfit", "--ram", f"{ram_gb:g}G"]
    if gpu_gb:
        cmd += ["--memory", f"{gpu_gb:g}G"]
    cmd += ["--max-context", str(num_ctx), "--codes", "recommend", "--json", "-n", "1000", "--min-fit", "good"]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=True).stdout
    return json.loads(out)


def valid_manual(ram_gb: float, gpu_gb: float | None) -> bool:
    return 0 < ram_gb <= MAX_GB and (gpu_gb is None or 0 < gpu_gb <= MAX_GB)


def manual_picks(ram_gb: float, gpu_gb: float | None, unified: bool, num_ctx: int, needed: int, reply: int, timeout_s: float, installed: list[str]) -> dict:
    gpu_gb = ram_gb if unified and not gpu_gb else gpu_gb  # a Mac's memory is both
    try:
        data = _llmfit_binary(ram_gb, gpu_gb, num_ctx)
        rows = data["models"]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        return {"mode": "local", "tokens_needed": needed, "hardware": None, "picks": [], "hint": MANUAL_HINT}
    hardware = {"name": "Numbers you entered", "memory_gb": gpu_gb or ram_gb, "unified": unified or not gpu_gb}
    return _picks(hardware, rows, needed, reply, timeout_s, installed)


def local_picks(num_ctx: int, needed: int, reply: int, timeout_s: float, installed: list[str]) -> dict:
    try:
        system = _llmfit("/api/v1/system")
        rows = _llmfit("/api/v1/models", {"limit": 1000, "min_fit": "good", "max_context": num_ctx})["models"]
    except (requests.RequestException, ValueError, KeyError):
        return {"mode": "local", "tokens_needed": needed, "hardware": None, "picks": [], "hint": HINT}
    hw = system.get("system", {})
    hardware = {"name": hw.get("gpu_name") or hw.get("cpu_name"), "memory_gb": hw.get("total_ram_gb") if hw.get("unified_memory") or not hw.get("has_gpu") else hw.get("gpu_vram_gb"),
                "unified": bool(hw.get("unified_memory"))}
    return _picks(hardware, rows, needed, reply, timeout_s, installed)


def _picks(hardware: dict, rows: list[dict], needed: int, reply: int, timeout_s: float, installed: list[str]) -> dict:
    usable = lambda m: all(isinstance(v, (int, float)) for v in (m.get("score"), (m.get("score_components") or {}).get("quality"), m.get("estimated_tps"), m.get("memory_required_gb"), m.get("memory_available_gb"))) and m["estimated_tps"] > 0
    candidates = [m for m in rows if m.get("ollama_name") and m.get("runnable", True) and m.get("fit_level") in ("perfect", "good") and usable(m)]
    above_floor = [m for m in candidates if m["score_components"]["quality"] >= QUALITY_FLOOR]
    quality = lambda m: m["score_components"]["quality"]
    picks = _choose([("Best quality", candidates, quality), ("Balanced", candidates, lambda m: m["score"]), ("Fastest", above_floor, lambda m: m["estimated_tps"])],
                    candidates, lambda m: m["score"], "ollama_name")
    out = []
    for labels, m in picks:
        tps = m.get("estimated_tps") or 0
        seconds = round((reply + (needed - reply) / PREFILL_SPEEDUP) / tps, 1) if tps else None
        out.append({"labels": labels, "tag": m["ollama_name"], "memory_needed_gb": m["memory_required_gb"], "memory_available_gb": m["memory_available_gb"],
                    "tokens_per_second": tps, "seconds_per_posting": seconds, "over_timeout": seconds is None or seconds > timeout_s,
                    "download_gb": m.get("disk_size_gb"), "installed": _is_installed(m["ollama_name"], installed)})
    return {"mode": "local", "tokens_needed": needed, "hardware": hardware, "picks": out,
            "hint": None if out else "No Ollama model fits this computer at the current context size. Try a smaller Context size."}


# --- Paid picks: OpenRouter's public price list (no key, cached 24 h) ---
_price_cache: dict = {"at": 0.0, "models": None}

def _price_list() -> list[dict]:
    if _price_cache["models"] is None or time.time() - _price_cache["at"] > PRICE_CACHE_S:
        r = requests.get(PRICE_LIST_URL, timeout=10)
        r.raise_for_status()
        _price_cache.update(at=time.time(), models=r.json()["data"])
    return _price_cache["models"]

def _norm(model_id: str) -> str:
    """Spelling-proof form of a model id: no vendor/'models/' prefix, no date stamp, '.' and '-' alike, lower case."""
    tail = model_id.lower().rsplit("/", 1)[-1].replace(".", "-")
    return re.sub(r"-(\d{8}|\d{4}-\d{2}-\d{2})$", "", tail)

def _standard(model_id: str) -> bool:
    """Ordinary synchronous chat model: no ':batch'-style variant (':free' is the one variant kept)."""
    return ":" not in model_id or model_id.endswith(":free")

def _priced(m: dict, needed: int, reply: int) -> dict | None:
    """One OpenRouter entry as {id, index, cost, context}, or None if it has no usable price, quality index or standard id."""
    try:
        pp, cp = float(m["pricing"]["prompt"]), float(m["pricing"]["completion"])
        index = m["benchmarks"]["artificial_analysis"]["intelligence_index"]
        ctx = int(m["context_length"])
    except (KeyError, TypeError, ValueError):
        return None
    if pp < 0 or cp < 0 or not isinstance(index, (int, float)) or not _standard(m["id"]):  # negative price = router
        return None
    return {"id": m["id"], "slug": m.get("canonical_slug") or m["id"], "index": index, "context": ctx, "cost": 1000 * ((needed - reply) * pp + reply * cp)}

def paid_picks(provider_models: list[str], list_error: str | None, openrouter: bool, needed: int, reply: int) -> dict:
    out = {"mode": "paid", "tokens_needed": needed, "reply_tokens": reply, "picks": [], "elsewhere": None, "hint": None}
    if list_error:
        return {**out, "hint": list_error}
    try:
        catalog = [m for m in _price_list() if isinstance(m, dict) and m.get("id")]
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return {**out, "hint": "Could not download the price list from OpenRouter. Check your internet connection and try again."}
    offered: dict[str, str] = {}  # OpenRouter entry id -> the provider's own id (the shortest one if several spell the same model)
    def offer(entry: dict, name: str):
        if entry["id"] not in offered or len(name) < len(offered[entry["id"]]):
            offered[entry["id"]] = name
    if openrouter:
        by_id = {k.lower(): m for m in reversed(catalog) for k in (m["id"], m.get("canonical_slug") or "")}
        for name in filter(_standard, provider_models):
            if m := by_id.get(name.lower()):
                offer(m, name)
    else:
        exact, loose = {}, {}
        for m in reversed(catalog):  # reversed: the first catalog entry wins a tie
            for k in (m["id"], m.get("canonical_slug") or ""):
                exact[k.lower().split("/", 1)[-1]] = loose[_norm(k)] = m
        for name in filter(_standard, provider_models):
            if m := exact.get(name.lower()) or loose.get(_norm(name)):
                offer(m, name)
    priced = [p for m in catalog if (p := _priced(m, needed, reply)) and p["context"] >= needed]
    mine = [p for p in priced if p["id"] in offered]
    if not mine:
        return {**out, "hint": "None of this provider's models are in OpenRouter's price list with a quality score, so there is nothing to compare. Type a model name yourself."}
    good = [p for p in mine if p["index"] >= PAID_QUALITY_FLOOR]
    value = [p for p in good if p["cost"] > 0]
    ratio = lambda p: (p["index"] / p["cost"], p["index"])
    picks = _choose([("Best value", value, ratio), ("Cheapest good enough", good, lambda p: (-p["cost"], p["index"])), ("Best quality", mine, lambda p: (p["index"], -p["cost"]))],
                    value, ratio, "id")
    out["picks"] = [{"labels": labels, "model": offered[p["id"]], "cost_per_1000": round(p["cost"], 4), "quality": p["index"], "context": p["context"]} for labels, p in picks]
    top = next((p for p in out["picks"] if "Best value" in p["labels"]), None)
    if top:
        mine_names = {_norm(n) for n in provider_models}  # same model under another vendor's id or spelling is still offered
        rivals = [p for p in priced if p["id"] not in offered and (openrouter or not {_norm(p["id"]), _norm(p["slug"])} & mine_names)
                  and p["index"] >= top["quality"] and p["cost"] <= top["cost_per_1000"] / 2]
        if rivals:
            c = min(rivals, key=lambda p: (p["cost"], -p["index"]))
            out["elsewhere"] = {"model": c["id"], "cost_per_1000": round(c["cost"], 4), "quality": c["index"]}
    return out
