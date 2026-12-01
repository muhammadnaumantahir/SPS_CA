"""Offline speech output using voices already installed on the host OS.

This adapter does not download voice models. It exposes only installed
system voices through pyttsx3 (SAPI5 on Windows, NSSpeechSynthesizer on
macOS, and eSpeak on Linux).
"""
from __future__ import annotations

import base64
import json
import os
import platform
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable, Optional


_MAX_TEXT_LENGTH = 4000


class LocalSystemTTSError(ValueError):
    """Raised when local system speech output is unavailable."""


class LocalSystemTTS:
    """Serialize system TTS access and return WAV bytes for the browser."""

    def __init__(
        self,
        *,
        engine_factory: Optional[Callable[[], Any]] = None,
        platform_name: str | None = None,
        powershell_executable: str | None = None,
        command_runner: Optional[Callable[..., Any]] = None,
    ) -> None:
        self._engine_factory = engine_factory
        self._platform_name = platform_name or platform.system()
        self._powershell_executable = powershell_executable
        self._command_runner = command_runner or subprocess.run
        self._lock = threading.RLock()

    @property
    def _uses_native_windows_speech(self) -> bool:
        return self._platform_name.lower() == "windows" and self._engine_factory is None

    def _run_powershell(self, script: str, *, timeout: int = 20) -> str:
        executable = self._powershell_executable or shutil.which("powershell.exe") or shutil.which("powershell")
        if not executable:
            raise LocalSystemTTSError(
                "Windows PowerShell was not found. Local system speech output is unavailable."
            )
        encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
        try:
            result = self._command_runner(
                [
                    executable,
                    "-NoLogo",
                    "-NoProfile",
                    "-NonInteractive",
                    "-EncodedCommand",
                    encoded,
                ],
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except Exception as exc:  # noqa: BLE001
            raise LocalSystemTTSError(f"Could not start Windows System.Speech: {exc}") from exc
        if int(getattr(result, "returncode", 1)) != 0:
            detail = str(getattr(result, "stderr", "") or getattr(result, "stdout", "") or "").strip()
            raise LocalSystemTTSError(
                "Windows System.Speech failed" + (f": {detail[:500]}" if detail else ".")
            )
        return str(getattr(result, "stdout", "") or "").strip()

    def _windows_voices(self) -> list[dict[str, Any]]:
        script = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
  $voices = @($synth.GetInstalledVoices() | Where-Object { $_.Enabled } | ForEach-Object {
    [PSCustomObject]@{
      id = $_.VoiceInfo.Name
      name = $_.VoiceInfo.Name
      languages = @($_.VoiceInfo.Culture.Name)
    }
  })
  ConvertTo-Json -InputObject $voices -Depth 4 -Compress
} finally {
  $synth.Dispose()
}
"""
        output = self._run_powershell(script)
        try:
            data = json.loads(output) if output else []
        except json.JSONDecodeError as exc:
            raise LocalSystemTTSError("Windows System.Speech returned invalid voice metadata.") from exc
        if data is None:
            data = []
        if isinstance(data, dict):
            data = [data]
        if not isinstance(data, list):
            raise LocalSystemTTSError("Windows System.Speech returned an unsupported voice list.")
        return [item for item in data if isinstance(item, dict)]

    @staticmethod
    def _language_code(language: str) -> str:
        requested = str(language or "en").strip().lower()
        if requested in {"ur-pk", "urdu"}:
            return "ur"
        if requested in {"en-us", "en-gb", "english", "auto"}:
            return "en"
        if requested in {"en", "ur"}:
            return requested
        raise LocalSystemTTSError("Local system TTS supports language selection for English or Urdu.")

    def _synthesize_windows(self, text: str, *, language: str, rate: int) -> bytes:
        language_code = self._language_code(language)
        rate_value = max(-10, min(10, round((rate - 175) / 10)))
        output_path: Path | None = None
        with tempfile.NamedTemporaryFile(prefix="mia-tts-", suffix=".wav", delete=False) as temporary:
            output_path = Path(temporary.name)
        text_b64 = base64.b64encode(text.encode("utf-8")).decode("ascii")
        path_b64 = base64.b64encode(str(output_path).encode("utf-8")).decode("ascii")
        script = f"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$text = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{text_b64}'))
$outputPath = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{path_b64}'))
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {{
  $voice = $synth.GetInstalledVoices() | Where-Object {{
    $_.Enabled -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq '{language_code}'
  }} | Select-Object -First 1
  if ($null -eq $voice) {{ throw 'No installed {language_code} system voice was found.' }}
  $synth.SelectVoice($voice.VoiceInfo.Name)
  $synth.Rate = {rate_value}
  $synth.SetOutputToWaveFile($outputPath)
  $synth.Speak($text)
  $synth.SetOutputToNull()
}} finally {{
  $synth.Dispose()
}}
"""
        try:
            self._run_powershell(script, timeout=45)
            if not output_path.is_file() or output_path.stat().st_size < 44:
                raise LocalSystemTTSError("Windows System.Speech did not create a WAV file.")
            audio = output_path.read_bytes()
            if audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
                raise LocalSystemTTSError("Windows System.Speech returned an invalid WAV file.")
            return audio
        finally:
            try:
                output_path.unlink(missing_ok=True)
            except OSError:
                pass

    def _create_engine(self) -> Any:
        if self._engine_factory is not None:
            return self._engine_factory()
        try:
            import pyttsx3
        except ImportError as exc:
            raise LocalSystemTTSError(
                "Local system speech output is not installed. Install the optional "
                "requirements-tts.txt dependencies and restart Mia."
            ) from exc
        try:
            return pyttsx3.init()
        except Exception as exc:  # noqa: BLE001
            raise LocalSystemTTSError(f"Could not initialize the installed system speech engine: {exc}") from exc

    @staticmethod
    def _voice_languages(voice: Any) -> set[str]:
        values: set[str] = set()
        for raw in getattr(voice, "languages", []) or []:
            if isinstance(raw, bytes):
                value = raw.decode("utf-8", errors="ignore")
            else:
                value = str(raw)
            value = value.replace(chr(5), "").replace("\\x05", "").replace(chr(0), "").strip().lower()
            for locale in value.replace("_", "-").split():
                language_code = locale.split("-", 1)[0]
                if language_code:
                    values.add(language_code)
        identity = " ".join((str(getattr(voice, "id", "")), str(getattr(voice, "name", "")))).lower()
        if "urdu" in identity or "ur-" in identity:
            values.add("ur")
        if "english" in identity or "en-" in identity:
            values.add("en")
        return values

    @classmethod
    def _choose_voice(cls, voices: list[Any], language: str) -> Any:
        requested = str(language or "en").strip().lower()
        if requested in {"ur-pk", "urdu"}:
            requested = "ur"
        elif requested in {"en-us", "en-gb", "english"}:
            requested = "en"
        if requested not in {"en", "ur", "auto"}:
            raise LocalSystemTTSError("Local system TTS supports language selection for English or Urdu.")
        preferred = "en" if requested == "auto" else requested
        for voice in voices:
            if preferred in cls._voice_languages(voice):
                return voice
        label = "Urdu" if preferred == "ur" else "English"
        raise LocalSystemTTSError(
            f"No installed {label} system voice was found. Install an {label} speech voice "
            "in your operating system, then restart Mia."
        )

    def status(self) -> dict[str, Any]:
        if self._uses_native_windows_speech:
            try:
                with self._lock:
                    voices = self._windows_voices()
                summary = [
                    {
                        "id": str(item.get("id", "")),
                        "name": str(item.get("name") or item.get("id", "")),
                        "languages": sorted({
                            str(locale).lower().split("-", 1)[0]
                            for locale in item.get("languages", [])
                            if str(locale).strip()
                        }),
                    }
                    for item in voices
                ]
                return {
                    "available": bool(summary),
                    "backend": "windows-system-speech",
                    "runtime_downloads": False,
                    "voice_count": len(summary),
                    "voices": summary[:50],
                    "languages": sorted({language for item in summary for language in item["languages"]}),
                }
            except LocalSystemTTSError as exc:
                return {
                    "available": False,
                    "backend": "windows-system-speech",
                    "error": str(exc),
                    "runtime_downloads": False,
                    "voices": [],
                }
        try:
            with self._lock:
                engine = self._create_engine()
                voices = list(engine.getProperty("voices") or [])
                available = bool(voices)
                summary = [
                    {
                        "id": str(getattr(voice, "id", "")),
                        "name": str(getattr(voice, "name", "") or getattr(voice, "id", "")),
                        "languages": sorted(self._voice_languages(voice)),
                    }
                    for voice in voices
                ]
                try:
                    engine.stop()
                except Exception:
                    pass
        except LocalSystemTTSError as exc:
            return {
                "available": False,
                "backend": "system-voice",
                "error": str(exc),
                "runtime_downloads": False,
                "voices": [],
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "available": False,
                "backend": "system-voice",
                "error": f"Could not enumerate installed voices: {exc}",
                "runtime_downloads": False,
                "voices": [],
            }
        return {
            "available": available,
            "backend": "system-voice",
            "runtime_downloads": False,
            "voice_count": len(summary),
            "voices": summary[:50],
            "languages": sorted({lang for item in summary for lang in item["languages"]}),
        }

    def synthesize(self, text: str, *, language: str = "en", rate: int = 175) -> bytes:
        text = str(text or "").strip()
        if not text:
            raise LocalSystemTTSError("Text to synthesize must not be empty.")
        if len(text) > _MAX_TEXT_LENGTH:
            raise LocalSystemTTSError(f"Speech text exceeds {_MAX_TEXT_LENGTH} characters.")
        rate = min(max(int(rate), 100), 240)
        if self._uses_native_windows_speech:
            with self._lock:
                return self._synthesize_windows(text, language=language, rate=rate)
        temporary_path: Path | None = None
        with self._lock:
            engine = self._create_engine()
            try:
                voices = list(engine.getProperty("voices") or [])
                if not voices:
                    raise LocalSystemTTSError("No installed system speech voices were found.")
                voice = self._choose_voice(voices, language)
                engine.setProperty("voice", voice.id)
                engine.setProperty("rate", rate)
                with tempfile.NamedTemporaryFile(prefix="mia-tts-", suffix=".wav", delete=False) as temporary:
                    temporary_path = Path(temporary.name)
                engine.save_to_file(text, str(temporary_path))
                engine.runAndWait()
                if not temporary_path.is_file() or temporary_path.stat().st_size < 44:
                    raise LocalSystemTTSError("The installed system speech engine did not create a WAV file.")
                audio = temporary_path.read_bytes()
                if audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
                    raise LocalSystemTTSError(
                        "The installed system voice did not produce WAV audio. "
                        "Choose another local speech engine."
                    )
                return audio
            except LocalSystemTTSError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise LocalSystemTTSError(f"Local speech synthesis failed: {exc}") from exc
            finally:
                try:
                    engine.stop()
                except Exception:
                    pass
                if temporary_path is not None:
                    try:
                        temporary_path.unlink(missing_ok=True)
                    except OSError:
                        pass


__all__ = ["LocalSystemTTS", "LocalSystemTTSError"]
