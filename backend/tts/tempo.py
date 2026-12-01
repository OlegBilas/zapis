"""Pitch-preserving tempo adjustment using the bundled PyAV filters."""
from fractions import Fraction
import math

import numpy as np


def change_tempo(audio: np.ndarray, sample_rate: int, speed: float) -> np.ndarray:
    if not math.isfinite(speed) or not 0.7 <= speed <= 1.5:
        raise ValueError("Speech speed must be between 0.7 and 1.5")
    if speed == 1.0 or not audio.size:
        return audio
    import av

    graph = av.filter.Graph()
    source = graph.add_abuffer(sample_rate=sample_rate, format="fltp", layout="mono", time_base=Fraction(1, sample_rate))
    tempo = graph.add("atempo", f"{speed:.6f}")
    sink = graph.add("abuffersink")
    source.link_to(tempo)
    tempo.link_to(sink)
    graph.configure()
    parts = []

    def drain():
        while True:
            try:
                parts.append(graph.pull().to_ndarray().reshape(-1).copy())
            except (BlockingIOError, EOFError):
                break

    for offset in range(0, len(audio), 4096):
        samples = np.ascontiguousarray(audio[offset:offset + 4096], dtype=np.float32).reshape(1, -1)
        frame = av.AudioFrame.from_ndarray(samples, format="fltp", layout="mono")
        frame.sample_rate = sample_rate
        frame.time_base = Fraction(1, sample_rate)
        frame.pts = offset
        graph.push(frame)
        drain()
    graph.push(None)
    drain()
    if not parts:
        raise RuntimeError("Tempo filter returned no audio")
    return np.concatenate(parts).astype(np.float32)
