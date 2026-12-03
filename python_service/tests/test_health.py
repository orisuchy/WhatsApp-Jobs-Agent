"""AI check and the 'Node stopped pushing' status."""
import time

from fastapi.testclient import TestClient

import main


class FakeLLM:
    model = "gemma-test"

    def __init__(self, reply="OK", error=None):
        self.reply, self.error = reply, error

    def complete(self, messages, schema=None, keep_alive=None):
        if self.error:
            raise self.error
        return self.reply


def test_ai_check_reports_ok_and_errors(monkeypatch):
    with TestClient(main.app) as c:
        monkeypatch.setattr(main, "llm_client", FakeLLM())
        r = c.post("/api/ai/check").json()
        assert r["ok"] is True and r["model"] == "gemma-test" and r["reply"] == "OK"
        monkeypatch.setattr(main, "llm_client", FakeLLM(error=ConnectionError("Connection refused")))
        r = c.post("/api/ai/check").json()
        assert r["ok"] is False and "Connection refused" in r["error"]
        assert main.llm_lock.acquire(blocking=False)  # released after a failure too
        main.llm_lock.release()


def test_ai_check_says_busy_while_a_posting_is_analysed(monkeypatch):
    monkeypatch.setattr(main, "llm_client", FakeLLM())
    with TestClient(main.app) as c:
        main.llm_lock.acquire()
        monkeypatch.setattr(main, "analysis_started", time.time() - 42)
        try:
            t0 = time.time()
            r = c.post("/api/ai/check").json()
        finally:
            main.llm_lock.release()
        assert r["ok"] is False and r["busy"] is True and "busy with a job posting for 4" in r["error"]
        assert time.time() - t0 < 10


def test_status_is_stale_when_node_stops_pushing(monkeypatch):
    with TestClient(main.app) as c:
        c.post("/state", json={"status": "ready", "last_message": "2026-12-03T10:00:00Z"})
        s = c.get("/api/status").json()
        assert s["status"] == "ready" and s["last_message"] == "2026-12-03T10:00:00Z"
        monkeypatch.setattr(main, "last_push", time.time() - main.NODE_STALE_S - 1)
        assert c.get("/api/status").json()["status"] == "stale"


def test_models_hints_when_ollama_is_missing(monkeypatch):
    err = ([], "Couldn't list models: refused")
    with TestClient(main.app) as c:
        monkeypatch.setattr(main, "list_models", lambda: err)
        monkeypatch.setenv("LLM_PROVIDER", "ollama")
        assert c.get("/api/models").json()["hint"] == "ollama_missing"
        monkeypatch.setenv("LLM_PROVIDER", "openai")
        assert "hint" not in c.get("/api/models").json()
        monkeypatch.setenv("LLM_PROVIDER", "ollama")
        monkeypatch.setattr(main, "list_models", lambda: (["m"], None))
        assert "hint" not in c.get("/api/models").json()
