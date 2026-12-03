"""Entry point for the packaged desktop app: the backend on a loopback port.

Passes the app object (not "main:app") so PyInstaller's frozen bundle needs no string import.
"""
import os

import uvicorn

import main


def server_config(env) -> tuple[str, int]:
    return "127.0.0.1", int(env.get("PORT") or "8000")


if __name__ == "__main__":
    host, port = server_config(os.environ)
    uvicorn.run(main.app, host=host, port=port, log_config=None)
