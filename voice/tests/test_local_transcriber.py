from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from voice.local_transcriber import (
    MAX_AUDIO_BYTES,
    LocalWhisperTranscriber,
    VoiceTranscriptionError,
)


def _model_folder(path: Path) -> Path:
    path.mkdir(parents=True)
    for name in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt"):
        (path / name).write_bytes(b"fixture")
    return path


def test_local_transcriber_uses_local_cpu_int8_model_and_removes_temp_audio(tmp_path):
    model_path = _model_folder(tmp_path / "faster-whisper-base")
    observed = {}

    class FakeModel:
        def transcribe(self, audio_path, **kwargs):
            audio_file = Path(audio_path)
            observed["audio_exists_during_transcription"] = audio_file.is_file()
            observed["audio_bytes"] = audio_file.read_bytes()
            observed["kwargs"] = kwargs
            return (
                iter([
                    SimpleNamespace(text=" Hello from Mia"),
                    SimpleNamespace(text=" offline voice"),
                ]),
                SimpleNamespace(language="en", language_probability=0.97, duration=2.5),
            )

    def factory(path, **kwargs):
        observed["model_path"] = path
        observed["model_kwargs"] = kwargs
        return FakeModel()

    transcriber = LocalWhisperTranscriber(
        model_path,
        cpu_threads=3,
        model_factory=factory,
    )
    result = transcriber.transcribe(
        b"fake-audio-content",
        mime_type="audio/webm;codecs=opus",
        language="en-US",
    )

    assert result["text"] == "Hello from Mia offline voice"
    assert result["language"] == "en"
    assert result["language_probability"] == pytest.approx(0.97)
    assert result["duration"] == pytest.approx(2.5)
    assert result["provider"] == "local-faster-whisper"
    assert observed["model_path"] == str(model_path.resolve())
    assert observed["model_kwargs"] == {
        "device": "cpu",
        "compute_type": "int8",
        "cpu_threads": 3,
    }
    assert observed["audio_exists_during_transcription"] is True
    assert observed["audio_bytes"] == b"fake-audio-content"
    assert observed["kwargs"]["vad_filter"] is True
    assert observed["kwargs"]["beam_size"] == 1
    assert Path(observed["model_path"]).is_dir()


def test_local_transcriber_refuses_missing_model_without_download(tmp_path):
    model_path = tmp_path / "missing-model"
    transcriber = LocalWhisperTranscriber(model_path, model_factory=lambda *a, **k: None)

    status = transcriber.status()
    assert status["available"] is False
    assert status["runtime_downloads"] is False
    assert len(status["missing_files"]) == 4

    with pytest.raises(VoiceTranscriptionError, match="will not download"):
        transcriber.transcribe(b"audio", mime_type="audio/wav", language="auto")

    assert model_path.exists() is False


def test_local_transcriber_rejects_unsupported_audio_format(tmp_path):
    model_path = _model_folder(tmp_path / "model")
    transcriber = LocalWhisperTranscriber(model_path, model_factory=lambda *a, **k: None)

    with pytest.raises(VoiceTranscriptionError, match="Unsupported audio format"):
        transcriber.transcribe(b"audio", mime_type="application/octet-stream")


def test_local_transcriber_rejects_invalid_language(tmp_path):
    model_path = _model_folder(tmp_path / "model")
    transcriber = LocalWhisperTranscriber(model_path, model_factory=lambda *a, **k: None)

    with pytest.raises(VoiceTranscriptionError, match="language must be"):
        transcriber.transcribe(b"audio", mime_type="audio/wav", language="fr")


def test_local_transcriber_enforces_audio_upload_limit(tmp_path):
    model_path = _model_folder(tmp_path / "model")
    transcriber = LocalWhisperTranscriber(model_path, model_factory=lambda *a, **k: None)

    with pytest.raises(VoiceTranscriptionError, match="16 MB"):
        transcriber.transcribe(b"x" * (MAX_AUDIO_BYTES + 1), mime_type="audio/wav")
