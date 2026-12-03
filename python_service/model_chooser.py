"""Model chooser: recommend local Ollama models for this computer, using the host's llmfit server."""
import os
from typing import Callable

import requests

DEFAULT_LLMFIT_URL = "http://host.docker.internal:8787"
QUALITY_FLOOR = 70       # "Fastest" only considers models at or above this llmfit quality score (0-100)
PREFILL_SPEEDUP = 10     # ponytail: rough guess, reading the prompt is ~10x faster than writing the reply; replace with llmfit's prefill_tps if it proves too coarse
HINT = "Job Agent could not reach llmfit on your computer. Install it with `brew install llmfit`, then start it with `llmfit serve` and click Help me choose again."


def _llmfit(path: str, params: dict | None = None) -> dict:
    base = (os.environ.get("LLMFIT_URL") or DEFAULT_LLMFIT_URL).rstrip("/")
    r = requests.get(base + path, params=params, timeout=10)
    r.raise_for_status()
    return r.json()


def _is_installed(tag: str, installed: list[str]) -> bool:
    return tag in installed or (":" not in tag and f"{tag}:latest" in installed)


def _pick_distinct(candidates: list[dict], rules: list[tuple[str, Callable]]) -> list[tuple[str, dict]]:
    """Each rule's best model that no earlier rule already took."""
    picks, taken = [], set()
    for label, key in rules:
        best = next((m for m in sorted(candidates, key=key, reverse=True) if m["ollama_name"] not in taken), None)
        if best:
            taken.add(best["ollama_name"])
            picks.append((label, best))
    return picks


def local_picks(num_ctx: int, needed: int, reply: int, timeout_s: float, installed: list[str]) -> dict:
    try:
        system = _llmfit("/api/v1/system")
        rows = _llmfit("/api/v1/models", {"limit": 1000, "min_fit": "good", "max_context": num_ctx})["models"]
    except (requests.RequestException, ValueError, KeyError):
        return {"mode": "local", "tokens_needed": needed, "hardware": None, "picks": [], "hint": HINT}
    hw = system.get("system", {})
    hardware = {"name": hw.get("gpu_name") or hw.get("cpu_name"), "memory_gb": hw.get("total_ram_gb") if hw.get("unified_memory") or not hw.get("has_gpu") else hw.get("gpu_vram_gb"),
                "unified": bool(hw.get("unified_memory"))}
    usable = lambda m: all(isinstance(v, (int, float)) for v in (m.get("score"), (m.get("score_components") or {}).get("quality"), m.get("estimated_tps"), m.get("memory_required_gb"), m.get("memory_available_gb"))) and m["estimated_tps"] > 0
    candidates = [m for m in rows if m.get("ollama_name") and m.get("runnable", True) and m.get("fit_level") in ("perfect", "good") and usable(m)]
    above_floor = [m for m in candidates if m["score_components"]["quality"] >= QUALITY_FLOOR]
    # distinct: assign in order Balanced, Best quality, Fastest; a collision takes the next best
    picks = _pick_distinct(candidates, [("Balanced", lambda m: m["score"]), ("Best quality", lambda m: m["score_components"]["quality"])])
    taken = {m["ollama_name"] for _, m in picks}
    picks += _pick_distinct([m for m in above_floor if m["ollama_name"] not in taken], [("Fastest", lambda m: m["estimated_tps"])])
    order = {"Best quality": 0, "Balanced": 1, "Fastest": 2}
    out = []
    for label, m in sorted(picks, key=lambda p: order[p[0]]):
        tps = m.get("estimated_tps") or 0
        seconds = round((reply + (needed - reply) / PREFILL_SPEEDUP) / tps, 1) if tps else None
        out.append({"label": label, "tag": m["ollama_name"], "memory_needed_gb": m["memory_required_gb"], "memory_available_gb": m["memory_available_gb"],
                    "tokens_per_second": tps, "seconds_per_posting": seconds, "over_timeout": seconds is None or seconds > timeout_s,
                    "download_gb": m.get("disk_size_gb"), "installed": _is_installed(m["ollama_name"], installed)})
    return {"mode": "local", "tokens_needed": needed, "hardware": hardware, "picks": out,
            "hint": None if out else "No Ollama model fits this computer at the current context size. Try a smaller Context size."}
