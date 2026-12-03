# PyInstaller onedir build of the backend. Run from desktop/: pyinstaller backend.spec --noconfirm
from pathlib import Path

svc = Path(SPECPATH).parent / "python_service"

a = Analysis(
    [str(svc / "desktop_entry.py")],
    pathex=[str(svc)],
    datas=[(str(svc / "static"), "static")],  # static/ only: never data/, files/, .env
    hiddenimports=[
        "uvicorn.logging", "uvicorn.loops.auto", "uvicorn.loops.asyncio",
        "uvicorn.protocols.http.auto", "uvicorn.protocols.http.h11_impl",
        "uvicorn.protocols.websockets.auto", "uvicorn.lifespan.on",
    ],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="job-agent-backend", console=True)
coll = COLLECT(exe, a.binaries, a.datas, name="backend")
