from __future__ import annotations

import base64
import json
import re
import wave
from pathlib import Path
from types import SimpleNamespace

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

def test_native_windows_system_speech_lists_installed_english_and_urdu_voices():
    def fake_run(command, **kwargs):
        script = base64.b64decode(command[-1]).decode("utf-16le")
        assert "Add-Type -AssemblyName System.Speech" in script
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps([
                {"id": "English Voice", "name": "English Voice", "languages": ["en-US"]},
                {"id": "Urdu Voice", "name": "Urdu Voice", "languages": ["ur-PK"]},
            ]),
            stderr="",
        )

    tts = LocalSystemTTS(
        platform_name="Windows",
        powershell_executable="powershell.exe",
        command_runner=fake_run,
    )

    status = tts.status()

    assert status["available"] is True
    assert status["backend"] == "windows-system-speech"
    assert status["languages"] == ["en", "ur"]
    assert status["runtime_downloads"] is False


def test_native_windows_system_speech_generates_wav_without_exposing_text_in_command():
    text = "السلام علیکم Mia"
    observed = {}

    def fake_run(command, **kwargs):
        script = base64.b64decode(command[-1]).decode("utf-16le")
        observed["script"] = script
        assert text not in script
        encoded_text = re.search(
            r"\$text = \[Text\.Encoding\]::UTF8\.GetString\(\[Convert\]::FromBase64String\('([^']+)'\)\)",
            script,
        ).group(1)
        observed["decoded_text"] = base64.b64decode(encoded_text).decode("utf-8")
        encoded_path = re.search(
            r"\$outputPath = \[Text\.Encoding\]::UTF8\.GetString\(\[Convert\]::FromBase64String\('([^']+)'\)\)",
            script,
        ).group(1)
        output_path = Path(base64.b64decode(encoded_path).decode("utf-8"))
        with wave.open(str(output_path), "wb") as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(16000)
            output.writeframes(b"\x00\x00" * 32)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    tts = LocalSystemTTS(
        platform_name="Windows",
        powershell_executable="powershell.exe",
        command_runner=fake_run,
    )
    audio = tts.synthesize(text, language="ur-PK", rate=190)

    assert audio[:4] == b"RIFF"
    assert audio[8:12] == b"WAVE"
    assert observed["decoded_text"] == text
    assert "TwoLetterISOLanguageName -eq 'ur'" in observed["script"]
    assert "System.Speech.Synthesis.SpeechSynthesizer" in observed["script"]
    assert "synth.Rate =" in observed["script"]


def test_native_windows_system_speech_reports_missing_language_voice():
    def fake_run(command, **kwargs):
        script = base64.b64decode(command[-1]).decode("utf-16le")
        if "ConvertTo-Json" in script:
            return SimpleNamespace(
                returncode=0,
                stdout=json.dumps([{"id": "English Voice", "name": "English Voice", "languages": ["en-US"]}]),
                stderr="",
            )
        return SimpleNamespace(returncode=1, stdout="", stderr="No installed ur system voice was found.")

    tts = LocalSystemTTS(
        platform_name="Windows",
        powershell_executable="powershell.exe",
        command_runner=fake_run,
    )
    with pytest.raises(LocalSystemTTSError, match="No installed ur"):
        tts.synthesize("السلام علیکم", language="ur-PK")

def test_native_windows_system_speech_handles_empty_voice_list():
    def fake_run(command, **kwargs):
        return SimpleNamespace(returncode=0, stdout="null", stderr="")

    tts = LocalSystemTTS(
        platform_name="Windows",
        powershell_executable="powershell.exe",
        command_runner=fake_run,
    )

    status = tts.status()

    assert status["available"] is False
    assert status["backend"] == "windows-system-speech"
    assert status["voices"] == []
    assert status["languages"] == []

