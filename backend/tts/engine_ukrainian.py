"""Ukrainian TTS adapter using a separate Python environment."""
from __future__ import annotations

import atexit
import json
import os
import math
import queue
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
        self._accent_process = None
        self._accent_lock = threading.Lock()
        self._rate = 0
        self._status = "idle"
        self._error = ""
        self._lock = threading.RLock()
        self.last_accented_text = ""
        atexit.register(self.close)
        atexit.register(self.close_accent_worker)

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
                    cwd=str(cache),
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

    def accentize(self, text, stress="dictionary"):
        """Prepare accents without downloading or initializing the speech model."""
        from ..config import _app_dir
        root = _app_dir()
        default = root / ".venv-ukrainian-tts" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        python = Path(os.environ.get("ZAPIS_UKRAINIAN_TTS_PYTHON", str(default))).resolve()
        if not python.is_file():
            raise RuntimeError("Run PREPARE-UKRAINIAN-TTS.cmd first")
        prepared = apply_dictionary(normalize_text(text), load_dictionary(root / "stress_uk.json"))
        with self._accent_lock:
            if self._accent_process is None or self._accent_process.poll() is not None:
                self._accent_process = subprocess.Popen(
                    [str(python), "-u", str(Path(__file__).with_name("ukrainian_worker.py").resolve())],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8",
                    cwd=str(root), env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            process = self._accent_process
            try:
                process.stdin.write(json.dumps({"op": "accent", "text": prepared, "stress": stress}) + "\n")
                process.stdin.flush()
                replies = queue.Queue(maxsize=1)
                def receive():
                    try:
                        replies.put(process.stdout.readline())
                    except Exception:
                        replies.put("")
                reader = threading.Thread(target=receive, daemon=True)
                reader.start()
                try:
                    line = replies.get(timeout=180)
                except queue.Empty as exc:
                    raise RuntimeError("Підготовка наголосів перевищила 180 секунд. Перевірте наявність моделей наголошення та повторіть спробу.") from exc
                if not line:
                    raise RuntimeError("Ukrainian accent worker exited unexpectedly")
                response = json.loads(line)
                if not response.get("ok"):
                    raise RuntimeError(response.get("error", "Accent preparation failed"))
            except Exception:
                self._stop_accent_worker()
                raise
        return response["text"]

    def _stop_accent_worker(self):
        if self._accent_process is not None:
            if self._accent_process.poll() is None:
                self._accent_process.kill()
            self._accent_process.wait()
            self._accent_process = None

    def close_accent_worker(self):
        with self._accent_lock:
            self._stop_accent_worker()

    def list_speakers(self):
        return list(SPEAKERS)

    def resolve_sample_rate(self, speaker, requested):
        self.initialize()
        return self._rate

    def synth_with_text(self, *args, **kwargs):
        with self._lock:
            audio = self.synth(*args, **kwargs)
            return audio, self.last_accented_text

    def synth(self, text, speaker=DEFAULT_SPEAKER, sample_rate=0, stress="dictionary", speed=1.0, **kwargs):
        if not math.isfinite(speed) or not 0.7 <= speed <= 1.5:
            raise ValueError("Ukrainian speech speed must be between 0.7 and 1.5")
        if not text.strip():
            return np.zeros(0, dtype=np.float32)
        if speaker not in SPEAKERS or stress not in ("dictionary", "model"):
            raise ValueError("Invalid Ukrainian TTS speaker or stress mode")
        from ..config import _app_dir
        pauses = kwargs.get("punctuation_pauses")
        if pauses is None:
            from ..config import get_settings
            pauses = get_settings().tts.pauses.model_dump()
        text = apply_dictionary(normalize_text(text), load_dictionary(_app_dir() / "stress_uk.json"))
        with self._lock, tempfile.TemporaryDirectory() as tmp:
            self.initialize()
            output = Path(tmp) / "speech.wav"
            from .punctuation import synthesize_phrases
            import re
            # The upstream formatter converts typographic dashes to hyphens.
            # Keep punctuation dashes distinguishable from word and range hyphens.
            def space_dash(match):
                left = text[match.start() - 1:match.start()]
                right = text[match.end():match.end() + 1]
                dash = match[0]
                if left.isdigit() and right.isdigit():
                    return dash
                return (" " if left and not left.isspace() else "") + dash + (
                    " " if right and not right.isspace() else ""
                )

            text = re.sub(r"[—–―]", space_dash, text)
            prepared = self._request(op="prepare", text=text, stress=stress)["text"]
            self.last_accented_text = re.sub(r"\+([аеєиіїоуюяАЕЄИІЇОУЮЯ])",
                                             lambda m: m[1] + "\u0301", prepared)

            def render_phrase(phrase):
                self._request(op="synth", text=phrase, speaker=speaker, stress=stress, output=str(output))
                with wave.open(str(output), "rb") as wav:
                    rate = wav.getframerate()
                    if wav.getnchannels() != 1 or wav.getsampwidth() != 2 or rate != self._rate:
                        raise RuntimeError("Expected mono PCM16 audio at the model sample rate")
                    audio = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2").astype(np.float32) / 32768
                if speed != 1.0:
                    from .tempo import change_tempo
                    audio = change_tempo(audio, rate, speed)
                return audio

            rate = self._rate
            if sample_rate and rate != sample_rate:
                raise RuntimeError("Invalid Ukrainian TTS sample rate")
            audio = synthesize_phrases(prepared, rate, render_phrase, pauses=pauses)
            if not audio.size:
                raise RuntimeError("Ukrainian TTS returned no speech")
            return audio


_engines = {}
_lock = threading.Lock()


def get_engine(device="cpu"):
    with _lock:
        if device not in _engines:
            _engines[device] = UkrainianEngine(device)
        return _engines[device]
