"""One narration path for voice samples and complete campaigns."""
from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import threading
from pathlib import Path

import numpy as np
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

from ..config import get_settings, _app_dir
from ..slides.pipeline import _write_wav, fade_edges, trim_edges
from ..tts.chunker import chunk_chapter
from ..tts.factory import get_engine
from ..tts.normalize import normalize_text
from ..tts.punctuation import split_phrases, uses_ukrainian_prosody

_lock = threading.Lock()


class VoiceOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    engine: Literal["silero", "piper", "edge", "yandex", "sber", "speechma", "ukrainian_tts"] = "piper"
    speaker: str = Field(default="ru_RU-irina-medium", min_length=1, max_length=100)
    stress: Literal["dictionary", "model"] = "dictionary"
    speed: float = Field(default=1.0, ge=0.7, le=1.5)
    normalize: bool = True
    accent: bool = False
    length_scale: float = Field(default=1.0, ge=0.5, le=2.0)


def synthesize(text: str, options: VoiceOptions, output: Path, *, punctuation_pauses: dict | None = None) -> dict:
    """Use existing Zapis voices, rejecting silent or broken provider replies."""
    with _lock:
        engine = get_engine(options.engine, device="cpu")
        if options.speaker not in engine.list_speakers():
            raise ValueError("Выберите голос из списка этого движка.")
        engine.initialize()
        if options.engine == "speechma" or (options.engine == "edge" and options.speaker.startswith("uk-UA-")):
            from ..tts.normalize_uk import normalize_text as normalize_uk
            text = normalize_uk(text) if options.normalize else text.strip()
        elif options.engine == "piper" and options.speaker.startswith("uk_"):
            from ..tts.normalize_uk import normalize_text as normalize_uk
            text = normalize_uk(text) if options.normalize else text.strip()
        else:
            text = normalize_text(text) if options.normalize and options.engine != "ukrainian_tts" else text.strip()
        settings = get_settings().tts
        ukrainian = uses_ukrainian_prosody(options.engine, options.speaker)
        pauses = punctuation_pauses if punctuation_pauses is not None else settings.pauses.model_dump()
        if options.accent and getattr(engine, "accepts_accent_marks", False):
            from ..tts.stress import get_accentizer
            accentizer = get_accentizer(settings.accent.model_size)
            try:
                text = accentizer.accentize(text)
            finally:
                accentizer.unload()
        rate = engine.resolve_sample_rate(options.speaker, 48000)
        synthesis = {}
        if options.engine == "piper":
            synthesis["length_scale"] = options.length_scale
        elif options.engine == "ukrainian_tts":
            synthesis["stress"] = options.stress
            synthesis["speed"] = options.speed
        elif options.engine == "silero":
            synthesis = {"put_accent": settings.silero.put_accent, "put_yo": settings.silero.put_yo}
        if ukrainian:
            synthesis["punctuation_pauses"] = pauses
        takes = []
        previous_pause = 0
        for paragraph in chunk_chapter(text):
            for chunk in paragraph:
                raw = np.asarray(engine.synth(chunk, speaker=options.speaker, sample_rate=rate, **synthesis), dtype=np.float32)
                if raw.ndim != 1 or not raw.size or not np.isfinite(raw).all() or float(np.max(np.abs(raw))) < 0.0001:
                    raise ValueError("Движок вернул тишину вместо речи. Выберите другой голос или повторите пробу.")
                if takes:
                    gap = previous_pause if ukrainian else max(180, previous_pause)
                    takes.append(np.zeros(round(rate * gap / 1000), dtype=np.float32))
                takes.append(fade_edges(trim_edges(raw, rate), rate))
                if options.engine in ("ukrainian_tts", "piper"):
                    boundaries = split_phrases(chunk, pauses if ukrainian else None)
                    previous_pause = boundaries[-1][1] if boundaries else 0
            if ukrainian:
                previous_pause = max(previous_pause, pauses["paragraph"])
        if not takes:
            raise ValueError("Текст озвучки пуст.")
        samples = np.concatenate(takes)
        output.parent.mkdir(parents=True, exist_ok=True)
        _write_wav(output, samples, rate)
        return {"engine": options.engine, "speaker": options.speaker, "sampleRate": rate,
                "seconds": round(len(samples) / rate, 3), "text": text,
                "sha256": hashlib.sha256(output.read_bytes()).hexdigest()}


def synthesize_cached(text: str, options: VoiceOptions, output: Path) -> dict:
    """Reuse Ukrainian scene audio when text, settings and dictionary are unchanged."""
    if options.engine != "ukrainian_tts":
        return synthesize(text, options, output)
    from ..tts.normalize_uk import normalize_text as normalize_uk
    from ..tts.stress_uk import apply_dictionary, load_dictionary
    prepared = apply_dictionary(normalize_uk(text), load_dictionary(_app_dir() / "stress_uk.json"))
    pauses = get_settings().tts.pauses.model_dump()
    key = hashlib.sha256(json.dumps({
        "version": 4, "text": prepared, "voice": options.model_dump(), "pauses": pauses
    }, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    cache = _app_dir() / "cache" / "ukrainian_scene_audio" / key
    wav, meta = cache / "audio.wav", cache / "meta.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    if wav.is_file() and meta.is_file():
        try:
            result = json.loads(meta.read_text(encoding="utf-8"))
            if hashlib.sha256(wav.read_bytes()).hexdigest() == result["sha256"]:
                shutil.copyfile(wav, output)
                return {**result, "cached": True, "text": text}
        except (OSError, ValueError, KeyError):
            pass
    result = synthesize(text, options, output, punctuation_pauses=pauses)
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        temp = Path(tmp)
        shutil.copyfile(output, temp / "audio.wav")
        (temp / "meta.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        (temp / "audio.wav").replace(wav)
        (temp / "meta.json").replace(meta)
    return {**result, "cached": False}
