"""Optional Ukrainian TTS adapter (robinhad/ukrainian-tts)."""
from __future__ import annotations

import io
import threading

import numpy as np

DEFAULT_SPEAKER = "oleksa"
SPEAKERS = ("oleksa", "dmytro", "mykyta", "tetiana", "lada")


class UkrainianEngine:
    name = "ukrainian_tts"
    # This flag controls Russian ruaccent, not Ukrainian combining accents.
    accepts_accent_marks = False

    def __init__(self, device: str = "cpu"):
        self._device = device if device in ("cpu", "cuda") else "cpu"
        self._model = None
        self._status = "idle"
        self._error = ""
        self._lock = threading.RLock()

    def initialize(self) -> None:
        with self._lock:
            if self._model is not None:
                return
            self._status = "loading"
            try:
                from ukrainian_tts.tts import TTS
                from ..config import _app_dir

                cache = _app_dir() / "cache" / "ukrainian_tts"
                cache.mkdir(parents=True, exist_ok=True)
                self._model = TTS(cache_folder=str(cache), device=self._device)
                self._status = "ready"
                self._error = ""
            except Exception as exc:
                self._status = "error"
                self._error = str(exc)
                raise

    def get_status(self) -> dict:
        return {"status": self._status, "engine": self.name,
                "speakers": self.list_speakers(), "error": self._error}

    def list_speakers(self) -> list:
        return list(SPEAKERS)

    def resolve_sample_rate(self, speaker: str, requested: int) -> int:
        self.initialize()
        return int(self._model.synthesizer.fs)

    def synth(self, text: str, speaker: str = DEFAULT_SPEAKER,
              sample_rate: int = 0, stress: str = "dictionary", **kwargs) -> np.ndarray:
        if not text.strip():
            return np.zeros(0, dtype=np.float32)
        if speaker not in SPEAKERS:
            raise ValueError(f"Unknown Ukrainian TTS speaker: {speaker}")
        if stress not in ("dictionary", "model"):
            raise ValueError(f"Unknown Ukrainian TTS stress mode: {stress}")
        self.initialize()
        import soundfile as sf

        with self._lock, io.BytesIO() as output:
            self._model.tts(text, speaker, stress, output)
            output.seek(0)
            audio, rate = sf.read(output, dtype="float32")
        if audio.ndim != 1 or not audio.size or not np.isfinite(audio).all():
            raise RuntimeError("Ukrainian TTS returned invalid mono audio")
        if sample_rate and rate != sample_rate:
            raise ValueError(f"Expected {sample_rate} Hz, got {rate} Hz")
        return audio


_engines = {}
_lock = threading.Lock()


def get_engine(device: str = "cpu") -> UkrainianEngine:
    with _lock:
        if device not in _engines:
            _engines[device] = UkrainianEngine(device)
        return _engines[device]
