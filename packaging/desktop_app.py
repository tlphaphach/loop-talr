"""Zero-terminal desktop entry point for LoopTalr (FastAPI + pywebview)."""

from __future__ import annotations

import argparse
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import uvicorn

from backend.config import Settings, get_bundle_root
from backend.main import create_app


def find_free_port(host: str = "127.0.0.1") -> int:
    """Bind an ephemeral TCP port on host and return the assigned port number."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        sock.listen(1)
        return int(sock.getsockname()[1])


def start_backend_server(
    port: int,
    settings: Settings | None = None,
    host: str = "127.0.0.1",
) -> tuple[uvicorn.Server, threading.Thread]:
    """Start the FastAPI app in a background daemon thread."""
    cfg = settings or Settings(host=host, port=port)
    app = create_app(cfg)
    config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_level="warning",
        access_log=False,
        log_config=None,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="looptalr-api", daemon=True)
    thread.start()
    return server, thread


def wait_for_health(
    port: int,
    host: str = "127.0.0.1",
    timeout_sec: float = 15.0,
) -> bool:
    """Poll /api/health until the local server responds with HTTP 200."""
    deadline = time.monotonic() + timeout_sec
    url = f"http://{host}:{port}/api/health"
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.0) as resp:
                if resp.status == 200:
                    return True
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        time.sleep(0.1)
    return False


def stop_backend_server(
    server: uvicorn.Server,
    thread: threading.Thread,
    timeout_sec: float = 5.0,
) -> None:
    """Signal uvicorn to exit and wait briefly for its thread to finish."""
    server.should_exit = True
    thread.join(timeout=timeout_sec)


def _verify_tts_bundle_assets() -> bool:
    """Verify required data directories exist for bundled TTS runtimes."""
    try:
        import piper_tts  # type: ignore[import-not-found]

        espeak_dir = Path(piper_tts.__file__).resolve().parent / "espeak-ng-data"
        if not espeak_dir.is_dir() or not any(espeak_dir.iterdir()):
            return False
    except ImportError:
        pass

    try:
        import vieneu  # type: ignore[import-not-found]

        voices_json = Path(vieneu.__file__).resolve().parent / "assets" / "voices_v3_turbo.json"
        if not voices_json.is_file():
            return False
    except ImportError:
        pass

    try:
        import faster_whisper  # type: ignore[import-not-found]

        vad_onnx = Path(faster_whisper.__file__).resolve().parent / "assets" / "silero_vad_v6.onnx"
        if not vad_onnx.is_file():
            return False
    except ImportError:
        pass

    try:
        from PIL import ImageFont

        font_path = get_bundle_root() / "assets" / "fonts" / "BeVietnamPro-Bold.ttf"
        if font_path.is_file():
            ImageFont.truetype(str(font_path), size=24).getbbox("LoopTalr")
    except Exception:
        return False

    return True


def run_smoke_test(data_dir: Path | None = None) -> bool:
    """Boot the embedded FastAPI server on a free port, verify /api/health and /api/tts/engines, and shut down."""
    import json

    if not _verify_tts_bundle_assets():
        return False

    port = find_free_port()
    settings = Settings(data_dir=data_dir, host="127.0.0.1", port=port) if data_dir else None
    server, thread = start_backend_server(port=port, settings=settings)
    try:
        if not wait_for_health(port=port, timeout_sec=15.0):
            return False
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/tts/engines", timeout=5.0) as resp:
            if resp.status != 200:
                return False
            payload = json.loads(resp.read().decode("utf-8"))
            engines = payload.get("engines") or []
            if not engines or engines[0].get("id") != "vieneu":
                return False
        return True
    finally:
        stop_backend_server(server, thread)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LoopTalr zero-terminal desktop launcher")
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="Start local server, verify /api/health returns 200, and exit.",
    )
    args = parser.parse_args(argv)

    if args.smoke_test:
        ok = run_smoke_test()
        return 0 if ok else 1

    import webview  # Imported lazily so headless tests do not require GUI toolkits

    port = find_free_port()
    server, thread = start_backend_server(port=port)
    if not wait_for_health(port=port, timeout_sec=15.0):
        stop_backend_server(server, thread)
        return 1

    url = f"http://127.0.0.1:{port}/"
    try:
        webview.create_window(
            title="LoopTalr",
            url=url,
            width=1360,
            height=880,
            min_size=(960, 640),
        )
        webview.start()
    finally:
        stop_backend_server(server, thread)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
