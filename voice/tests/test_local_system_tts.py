from __future__ import annotations

import wave
from pathlib import Path

import pytest

from voice.local_system_tts import LocalSystemTTS, LocalSystemTTSError


class FakeVoice:
    def __init__(self, voice_id: str, name: str, languages: list[bytes | str]):
        self.id = voice_id
        self.name = name
        self.languages = languages


class FakeEngine:
    def __init__(self, voices):
        self.voices = voices
        self.properties = {}
        self.output_path = None
        self.stopped = False

    def getProperty(self, name):
        if name == "voices":
            return self.voices
        return self.properties.get(name)

    def setProperty(self, name, value):
        self.properties[name] = value

    def save_to_file(self, text, path):
        self.output_path = Path(path)
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(self.output_path), "wb") as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(16000)
            output.writeframes(b"\x00\x00" * 16)

    def runAndWait(self):
        return None

    def stop(self):
        self.stopped = True


def test_local_system_tts_reports_installed_languages_and_voice_names():
    voices = [
        FakeVoice("voice-en", "English Desktop", [b"\x05en-US"]),
        FakeVoice("voice-ur", "Urdu Desktop", [b"\x05ur-PK"]),
    ]
    tts = LocalSystemTTS(engine_factory=lambda: FakeEngine(voices))

    status = tts.status()

    assert status["available"] is True
    assert status["runtime_downloads"] is False
    assert status["languages"] == ["en", "pk", "ur"]
    assert status["voice_count"] == 2


def test_local_system_tts_synthesizes_wav_using_matching_voice_and_cleans_temp_file():
    engine = FakeEngine([
        FakeVoice("voice-en", "English Desktop", [b"\x05en-US"]),
        FakeVoice("voice-ur", "Urdu Desktop", [b"\x05ur-PK"]),
    ])
    tts = LocalSystemTTS(engine_factory=lambda: engine)

    audio = tts.synthesize("Hello from Mia.", language="en-US", rate=190)

    assert audio[:4] == b"RIFF"
    assert audio[8:12] == b"WAVE"
    assert engine.properties["voice"] == "voice-en"
    assert engine.properties["rate"] == 190
    assert engine.output_path is not None
    assert engine.output_path.exists() is False
    assert engine.stopped is True


def test_local_system_tts_selects_urdu_voice_and_rejects_missing_language():
    urdu = FakeVoice("voice-ur", "Urdu Desktop", [b"\x05ur-PK"])
    engine = FakeEngine([urdu])
    tts = LocalSystemTTS(engine_factory=lambda: engine)

    audio = tts.synthesize("السلام علیکم", language="ur-PK")
    assert audio[:4] == b"RIFF"
    assert engine.properties["voice"] == "voice-ur"

    missing = LocalSystemTTS(
        engine_factory=lambda: FakeEngine([
            FakeVoice("voice-en", "English Desktop", [b"\x05en-US"]),
        ])
    )
    with pytest.raises(LocalSystemTTSError, match="No installed Urdu"):
        missing.synthesize("السلام علیکم", language="ur-PK")


def test_local_system_tts_rejects_empty_and_oversized_text():
    tts = LocalSystemTTS(engine_factory=lambda: FakeEngine([]))
    with pytest.raises(LocalSystemTTSError, match="must not be empty"):
        tts.synthesize(" ")
    with pytest.raises(LocalSystemTTSError, match="4000 characters"):
        tts.synthesize("x" * 4001)

def test_system_voice_locale_parser_handles_literal_sapi_prefix():
    voice = FakeVoice("voice-ur", "Urdu Desktop", [r"\x05ur-PK"])
    assert LocalSystemTTS._voice_languages(voice) == {"ur"}

