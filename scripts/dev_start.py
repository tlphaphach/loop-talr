"""Dev-only launcher that starts FastAPI (uvicorn) and the Vite dev server."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    venv_python = REPO_ROOT / ".venv" / "Scripts" / "python.exe"
    if not venv_python.exists():
        venv_python = REPO_ROOT / ".venv" / "bin" / "python"
    python_exe = str(venv_python if venv_python.exists() else Path(sys.executable))

    backend_proc = subprocess.Popen(
        [python_exe, "-m", "uvicorn", "backend.main:app", "--reload", "--host", "127.0.0.1", "--port", "8000"],
        cwd=str(REPO_ROOT),
    )
    frontend_proc = subprocess.Popen(
        ["npm", "run", "dev"],
        cwd=str(REPO_ROOT / "frontend"),
        shell=(sys.platform == "win32"),
    )

    print("LoopTalr dev servers started:")
    print("  Backend:  http://127.0.0.1:8000")
    print("  Frontend: http://localhost:5173")
    print("Press Ctrl+C to stop both.")

    try:
        while True:
            if backend_proc.poll() is not None or frontend_proc.poll() is not None:
                break
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for proc in (frontend_proc, backend_proc):
            if proc.poll() is None:
                proc.terminate()
        for proc in (frontend_proc, backend_proc):
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    main()
