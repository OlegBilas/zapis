"""Ukrainian TTS adapter using a separate Python environment."""
from __future__ import annotations

import atexit
import json
import os
import shutil
import math
import subprocess
import tempfile
import threading
import wave
from pathlib import Path

import numpy as np

from .normalize_uk import normalize_text
from .stress_uk import apply_dictionary, load_dictionary

DEFAULT_SPEAKER = "oleksa"
SPEAKERS = ("oleksa", "dmytro", "mykyta", "tetiana", "lada")


class UkrainianEngine:
    name = "ukrainian_tts"
    accepts_accent_marks = False
    language = "uk"

    def __init__(self, device: str = "cpu"):
        self._device = device if device in ("cpu", "cuda") else "cpu"
        self._process = None
        self._rate = 0
        self._status = "idle"
        self._error = ""
        self._lock = threading.RLock()
        atexit.register(self.close)

    def close(self):
        with self._lock:
            if self._process is not None:
                self._process.kill()
                self._process.wait()
                self._process = None
            self._status = "idle"

    def _request(self, **request):
        p = self._process
        p.stdin.write(json.dumps(request, ensure_ascii=True) + "\n")
        p.stdin.flush()
        line = p.stdout.readline()
        if not line:
            raise RuntimeError("Ukrainian TTS worker exited unexpectedly")
        response = json.loads(line)
        if not response["ok"]:
            raise RuntimeError(response["error"])
        return response

    def initialize(self):
        with self._lock:
            if self._process is not None and self._process.poll() is None and self._status == "ready":
                return
            from ..config import _app_dir
            root = _app_dir()
            default = root / ".venv-ukrainian-tts" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            python = Path(os.environ.get("ZAPIS_UKRAINIAN_TTS_PYTHON", str(default)))
            cache = root / "cache" / "ukrainian_tts"
            cache.mkdir(parents=True, exist_ok=True)
            self._status = "loading"
            try:
                if not python.is_file():
                    raise RuntimeError("Run PREPARE-UKRAINIAN-TTS.cmd first")
                worker = Path(__file__).with_name("ukrainian_worker.py")
                self._process = subprocess.Popen(
                    [str(python), "-u", str(worker)], stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, text=True, encoding="utf-8",
                    env={**os.environ, "PYTHONIOENCODING": "utf-8"})
                self._rate = int(self._request(op="init", cache=str(cache), device=self._device)["rate"])
                self._status = "ready"
                self._error = ""
            except Exception as exc:
                self.close()
                self._status = "error"
                self._error = str(exc)
                raise

    def get_status(self):
        return {"status": self._status, "engine": self.name,
                "speakers": self.list_speakers(), "error": self._error}

    def list_speakers(self):
        return list(SPEAKERS)

    def resolve_sample_rate(self, speaker, requested):
        self.initialize()
        return self._rate

    def synth(self, text, speaker=DEFAULT_SPEAKER, sample_rate=0, stress="dictionary", speed=1.0, **kwargs):
        if not math.isfinite(speed) or not 0.7 <= speed <= 1.5:
            raise ValueError("Ukrainian speech speed must be between 0.7 and 1.5")
        if not text.strip():
            return np.zeros(0, dtype=np.float32)
        if speaker not in SPEAKERS or stress not in ("dictionary", "model"):
            raise ValueError("Invalid Ukrainian TTS speaker or stress mode")
        from ..config import _app_dir
        text = apply_dictionary(normalize_text(text), load_dictionary(_app_dir() / "stress_uk.json"))
        with self._lock, tempfile.TemporaryDirectory() as tmp:
            self.initialize()
            output = Path(tmp) / "speech.wav"
            self._request(op="synth", text=text, speaker=speaker, stress=stress, output=str(output))
            if speed != 1.0:
                ffmpeg = shutil.which("ffmpeg")
                if not ffmpeg:
                    raise RuntimeError("Install FFmpeg and add it to PATH to change speech speed")
                adjusted = Path(tmp) / "adjusted.wav"
                subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-y", "-i", str(output),
                                "-af", f"atempo={speed:.6f}", "-c:a", "pcm_s16le", str(adjusted)],
                               check=True, capture_output=True, timeout=120)
                output = adjusted
            with wave.open(str(output), "rb") as wav:
                rate = wav.getframerate()
                if wav.getnchannels() != 1 or wav.getsampwidth() != 2:
                    raise RuntimeError("Expected mono PCM16 audio")
                audio = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2").astype(np.float32) / 32768
            if not audio.size or rate != self._rate or (sample_rate and rate != sample_rate):
                raise RuntimeError("Invalid Ukrainian TTS audio or sample rate")
            return audio


_engines = {}
_lock = threading.Lock()


def get_engine(device="cpu"):
    with _lock:
        if device not in _engines:
            _engines[device] = UkrainianEngine(device)
        return _engines[device]
