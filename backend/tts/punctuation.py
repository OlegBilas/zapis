"""Explicit phrase boundaries shared by the Ukrainian speech engines."""
from __future__ import annotations

import re

import numpy as np

_WORD = re.compile(r"\w", re.UNICODE)
_ABBREVIATIONS = re.compile(
    r"\b(?:рр?|ст|тис|млн|млрд|грн|коп|ім|вул|пров|буд|кв|обл|рай|м|с|смт|проф|доц|акад|рис|табл|див|напр|т|д|п|тд|тп|mr|mrs|dr|etc)\.", re.I
)
_INITIAL = re.compile(r"(?<!\w)[А-ЯІЇЄҐA-Z]\.", re.I)
_ENDING = re.compile(r"([.!?…,;:—–-]+)[\s»”\"')\]}]*$")
_QUESTION_WORD = re.compile(
    r"\b(?:хто|що|кого|кому|чим|чого|де|куди|звідки|коли|чому|навіщо|"
    r"як|скільки|котр\w*|який|яка|яке|які|якого|якою|яким|яких)\b", re.I
)

def uses_ukrainian_prosody(engine: str, speaker: str) -> bool:
    return (
        engine in ("ukrainian_tts", "speechma")
        or (engine == "piper" and speaker.startswith("uk_"))
        or (engine == "edge" and speaker.startswith("uk-UA-"))
    )


def split_phrases(text: str, pauses: dict | None = None) -> list[tuple[str, int]]:
    """Keep punctuation with its phrase; do not cut decimals or abbreviations."""
    settings = pauses or {}
    comma = settings.get("uk_comma", 160)
    clause = settings.get("uk_clause", 240)
    sentence = settings.get("uk_sentence", 350)
    # Stress preparation lowercases text and may insert '+' before vowels.
    positions = [index for index, char in enumerate(text) if char not in "+\u0301"]
    plain = "".join(text[index] for index in positions)
    protected = {positions[match.end() - 1] for pattern in (_ABBREVIATIONS, _INITIAL) for match in pattern.finditer(plain)}
    parts: list[tuple[str, int]] = []
    start = index = 0
    while index < len(text):
        char = text[index]
        before = text[index - 1] if index else ""
        after = text[index + 1] if index + 1 < len(text) else ""
        delay = None
        if char in ".,":
            if before.isdigit() and after.isdigit():
                index += 1
                continue
            if char == "." and index in protected:
                index += 1
                continue
            delay = comma if char == "," else sentence
        elif char in "!?…":
            delay = sentence
        elif char in ":;":
            if char == ":" and before.isdigit() and after.isdigit():
                index += 1
                continue
            delay = clause
        elif char in "—–" or (char == "-" and before.isspace() and after.isspace()):
            if before.isdigit() and after.isdigit():
                index += 1
                continue
            delay = clause
        elif char in "\r\n":
            delay = sentence
        if delay is None:
            index += 1
            continue
        end = index + 1
        while end < len(text) and text[end] in '.!?…»”"\')]}\r\n':
            if text[end] in ".!?…\r\n":
                delay = max(delay, sentence)
            end += 1
        fragment = text[start:end].strip()
        if _WORD.search(fragment):
            parts.append((fragment, delay))
        elif parts:
            previous, previous_delay = parts[-1]
            parts[-1] = (previous + fragment, max(previous_delay, delay))
        start = index = end
    tail = text[start:].strip()
    if _WORD.search(tail):
        parts.append((tail, 0))
    return parts


def quiet_samples(audio: np.ndarray, from_end: bool = False) -> int:
    data = audio[::-1] if from_end else audio
    audible = np.flatnonzero(np.abs(data) > 0.0001)
    return int(audible[0]) if audible.size else len(data)


def _trim_phrase_margins(audio: np.ndarray, sample_rate: int) -> np.ndarray:
    frame_size = max(1, sample_rate // 100)
    padded = np.pad(audio, (0, -len(audio) % frame_size))
    rms = np.sqrt(np.mean(padded.reshape(-1, frame_size) ** 2, axis=1))
    audible = np.flatnonzero(rms > max(0.0001, 0.008 * float(rms.max())))
    if not audible.size:
        return audio
    return audio[audible[0] * frame_size:(audible[-1] + 1) * frame_size]


def _shape_ending(audio: np.ndarray, sample_rate: int, phrase: str) -> np.ndarray:
    ending = _ENDING.search(phrase)
    if not ending:
        return audio
    marks = ending[1]
    plain = phrase.replace("+", "").replace("\u0301", "")
    if "?" in marks:
        # Let the model handle questions with an explicit interrogative word.
        change = 0.0 if _QUESTION_WORD.search(plain) else 0.045
    elif "!" in marks:
        change = -0.035
    elif marks == ".":
        change = -0.04
    else:
        return audio

    end = len(audio) - quiet_samples(audio, True)
    start = max(quiet_samples(audio), end - round(sample_rate * 0.28))
    if end - start < round(sample_rate * 0.08):
        return audio

    # Smoothly vary the playback rate over only the ending. The small change
    # avoids a splice and affects duration by a few milliseconds.
    positions = np.arange(end - start, dtype=np.float64)
    progress = positions / (len(positions) - 1)
    output_positions = positions - change * positions * progress ** 2 / 3
    output_grid = np.arange(round(output_positions[-1]) + 1)
    tail = audio[start:end]
    if "!" in marks:
        headroom = max(0.0, 1 - float(np.max(np.abs(tail))))
        tail = tail * (1 + min(0.09, headroom) * np.sin(np.pi * progress) ** 2)
    tail = np.interp(output_grid, output_positions, tail)
    return np.concatenate((audio[:start], tail, audio[end:])).astype(np.float32)


def synthesize_phrases(text: str, sample_rate: int, render, *, pauses: dict | None = None) -> np.ndarray:
    """Ensure minimum gaps without doubling silence already produced by a model."""
    from .assemble import fade_edges

    pieces = []
    previous = None
    previous_delay = 0
    for phrase, delay in split_phrases(text, pauses):
        audio = np.asarray(render(phrase), dtype=np.float32)
        if audio.ndim != 1 or not audio.size or not np.isfinite(audio).all():
            raise RuntimeError("Speech engine returned invalid phrase audio")
        if pauses is not None:
            # Models may return long silent margins. The configured pause
            # replaces those margins so a short comma stays a short break.
            audio = _shape_ending(_trim_phrase_margins(audio, sample_rate), sample_rate, phrase)
        if previous is not None:
            quiet = quiet_samples(previous, True) + quiet_samples(audio)
            missing = max(0, round(previous_delay * sample_rate / 1000) - quiet)
            if missing:
                pieces.append(np.zeros(missing, dtype=np.float32))
        pieces.append(fade_edges(audio, sample_rate))
        previous, previous_delay = audio, delay
    return np.concatenate(pieces) if pieces else np.zeros(0, dtype=np.float32)
