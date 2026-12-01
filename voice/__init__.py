"""Local voice input for Mia."""

from .local_transcriber import LocalWhisperTranscriber, VoiceTranscriptionError

__all__ = ["LocalWhisperTranscriber", "VoiceTranscriptionError"]
