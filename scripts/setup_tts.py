from __future__ import annotations

import argparse
import subprocess
import sys

from backend.config import Settings
from backend.providers.tts.manager import TTSManager


def main() -> int:
    parser = argparse.ArgumentParser(description="LoopTalr TTS setup helper")
    parser.add_argument(
        "--engine",
        choices=["all", "piper", "vieneu", "valtec"],
        default="all",
        help="Target TTS engine to inspect or install",
    )
    parser.add_argument(
        "--download-piper-voice",
        default="vi_VN-vais1000-medium",
        help="Pre-download a Piper Vietnamese voice model",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="Only list current TTS engine status without installing",
    )
    args = parser.parse_args()

    cfg = Settings()
    manager = TTSManager(models_dir=cfg.models_dir / "tts")

    if args.list:
        for eng in manager.list_engines():
            print(f"- {eng['id']}: {eng['name']} [{eng['status']}] installed={eng['installed']}")
        return 0

    if args.engine in ("all", "piper"):
        piper = manager.get_provider("piper")
        if not piper.is_available():
            print("Installing piper-tts...")
            subprocess.check_call([sys.executable, "-m", "pip", "install", "piper-tts"])
        if args.download_piper_voice:
            print(f"Ensuring Piper voice '{args.download_piper_voice}'...")
            piper._ensure_voice_files(args.download_piper_voice)  # type: ignore[attr-defined]
            print("Piper voice ready.")

    if args.engine in ("vieneu", "valtec"):
        print(
            f"Optional engine '{args.engine}' can be installed when its wheel/repo is configured in pyproject.toml. "
            "Piper TTS is already ready out of the box."
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
