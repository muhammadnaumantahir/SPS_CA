"""Download a faster-whisper model once for subsequent offline use.

This setup utility may access Hugging Face. Mia's chat runtime never downloads
models; it loads only the local directory created by this script.
"""
from __future__ import annotations

import argparse
from pathlib import Path


MODEL_REPOSITORIES = {
    "tiny": "Systran/faster-whisper-tiny",
    "base": "Systran/faster-whisper-base",
    "small": "Systran/faster-whisper-small",
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=sorted(MODEL_REPOSITORIES), default="base")
    parser.add_argument("--destination", type=Path, default=None)
    args = parser.parse_args()

    destination = args.destination or (Path("models/voice") / f"faster-whisper-{args.model}")
    destination = destination.expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)

    try:
        from huggingface_hub import snapshot_download
    except ImportError as exc:
        parser.error(f"Install requirements-voice.txt first: {exc}")

    snapshot_download(
        repo_id=MODEL_REPOSITORIES[args.model],
        local_dir=str(destination),
    )
    required = ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt")
    missing = [name for name in required if not (destination / name).is_file()]
    if missing:
        parser.error("Downloaded model is incomplete; missing: " + ", ".join(missing))
    print(f"Local voice model ready: {destination}")
    print("Mia can now transcribe audio without downloading model files at runtime.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
