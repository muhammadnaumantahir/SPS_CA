"""Offline speech-to-text using a preinstalled local faster-whisper model.

The runtime never downloads models. A model must already exist on disk with
its CTranslate2 weights, config, tokenizer and vocabulary.
"""
from __future__ import annotations

import os
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable, Optional


DEFAULT_MODEL_PATH = Path("models/voice/faster-whisper-base")
MAX_AUDIO_BYTES = 16 * 1024 * 1024
SUPPORTED_MIME_TYPES = {
    "audio/webm": ".webm",
    "audio/webm;codecs=opus": ".webm",
    "audio/ogg": ".ogg",
    "audio/ogg;codecs=opus": ".ogg",
    "audio/mp4": ".mp4",
    "audio/aac": ".aac",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/mpeg": ".mp3",
}
REQUIRED_MODEL_FILES = ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt")


class VoiceTranscriptionError(ValueError):
    """Raised when offline voice transcription cannot run safely."""


class LocalWhisperTranscriber:
    """Lazy CPU/int8 Whisper model loader that only accepts a local model path."""

    def __init__(
        self,
        model_path: str | Path | None = None,
        *,
        cpu_threads: int | None = None,
        model_factory: Optional[Callable[..., Any]] = None,
    ) -> None:
        configured = model_path or os.environ.get("MIA_WHISPER_MODEL_PATH") or DEFAULT_MODEL_PATH
        self.model_path = Path(configured).expanduser().resolve()
        self.cpu_threads = max(1, int(cpu_threads or min(4, max(1, (os.cpu_count() or 2) - 1))))
        self._model_factory = model_factory
        self._model: Any = None
        self._lock = threading.RLock()

    def status(self) -> dict[str, Any]:
        missing = [
            filename
            for filename in REQUIRED_MODEL_FILES
            if not (self.model_path / filename).is_file()
        ]
        try:
            import importlib.util
            installed = self._model_factory is not None or importlib.util.find_spec("faster_whisper") is not None
        except (ImportError, ValueError):
            installed = self._model_factory is not None
        return {
            "available": installed and not missing,
            "backend_installed": installed,
            "model_path": str(self.model_path),
            "missing_files": missing,
            "device": "cpu",
            "compute_type": "int8",
            "runtime_downloads": False,
        }

    def _load_model(self) -> Any:
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is not None:
                return self._model
            status = self.status()
            if not status["backend_installed"]:
                raise VoiceTranscriptionError(
                    "Offline voice support is not installed. Install the optional "
                    "requirements-voice.txt dependencies, then restart Mia."
                )
            if status["missing_files"]:
                missing = ", ".join(status["missing_files"])
                raise VoiceTranscriptionError(
                    "The local Whisper model is not installed or is incomplete. "
                    f"Missing: {missing}. Run scripts/download_voice_model.py once while online; "
                    "Mia will not download model files during runtime."
                )
            factory = self._model_factory
            if factory is None:
                try:
                    from faster_whisper import WhisperModel
                except ImportError as exc:
                    raise VoiceTranscriptionError(
                        "faster-whisper is not installed. Install requirements-voice.txt."
                    ) from exc
                factory = WhisperModel
            try:
                self._model = factory(
                    str(self.model_path),
                    device="cpu",
                    compute_type="int8",
                    cpu_threads=self.cpu_threads,
                )
            except Exception as exc:  # noqa: BLE001
                raise VoiceTranscriptionError(
                    f"Could not load the local Whisper model at {self.model_path}: {exc}"
                ) from exc
            return self._model

    @staticmethod
    def _normalize_mime_type(value: str) -> str:
        return str(value or "").split(";", 1)[0].strip().lower()

    def transcribe(
        self,
        audio: bytes,
        *,
        mime_type: str,
        language: str = "auto",
    ) -> dict[str, Any]:
        if not isinstance(audio, (bytes, bytearray)) or not audio:
            raise VoiceTranscriptionError("No audio data was received.")
        if len(audio) > MAX_AUDIO_BYTES:
            raise VoiceTranscriptionError(
                f"Audio exceeds the {MAX_AUDIO_BYTES // (1024 * 1024)} MB upload limit."
            )
        original_mime = str(mime_type or "").strip().lower()
        normalized_mime = self._normalize_mime_type(original_mime)
        suffix = SUPPORTED_MIME_TYPES.get(original_mime) or SUPPORTED_MIME_TYPES.get(normalized_mime)
        if suffix is None:
            raise VoiceTranscriptionError(
                "Unsupported audio format. Use WebM/Opus, OGG, MP4, AAC, WAV or MP3."
            )
        language = str(language or "auto").strip().lower()
        if language in {"en-us", "en-gb"}:
            language = "en"
        elif language in {"ur-pk"}:
            language = "ur"
        if language not in {"auto", "en", "ur"}:
            raise VoiceTranscriptionError("Offline voice language must be auto, en or ur.")

        model = self._load_model()
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(prefix="mia-voice-", suffix=suffix, delete=False) as temporary:
                temporary.write(audio)
                temporary.flush()
                temporary_path = Path(temporary.name)
            with self._lock:
                segments, info = model.transcribe(
                    str(temporary_path),
                    language=None if language == "auto" else language,
                    beam_size=1,
                    vad_filter=True,
                    condition_on_previous_text=False,
                )
                materialized = list(segments)
            transcript = " ".join(
                str(getattr(segment, "text", "") or "").strip()
                for segment in materialized
                if str(getattr(segment, "text", "") or "").strip()
            ).strip()
            if not transcript:
                raise VoiceTranscriptionError("No speech was detected in the recording.")
            return {
                "text": transcript[:12000],
                "language": str(getattr(info, "language", "") or language or "unknown"),
                "language_probability": float(getattr(info, "language_probability", 0.0) or 0.0),
                "duration": float(getattr(info, "duration", 0.0) or 0.0),
                "segments": len(materialized),
                "provider": "local-faster-whisper",
            }
        except VoiceTranscriptionError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise VoiceTranscriptionError(f"Offline transcription failed: {exc}") from exc
        finally:
            if temporary_path is not None:
                try:
                    temporary_path.unlink(missing_ok=True)
                except OSError:
                    pass


__all__ = [
    "DEFAULT_MODEL_PATH",
    "MAX_AUDIO_BYTES",
    "LocalWhisperTranscriber",
    "VoiceTranscriptionError",
]
