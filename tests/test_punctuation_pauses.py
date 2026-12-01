"""Deterministic punctuation and waveform checks; no downloads or provider calls."""
import sys
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.tts.punctuation import split_phrases, synthesize_phrases
from backend.tts.engine_ukrainian import UkrainianEngine


class PunctuationTests(unittest.TestCase):
    def test_agreed_punctuation(self):
        self.assertEqual(split_phrases("Перше, друге: третє — четверте. Далі!"), [
            ("Перше,", 160), ("друге:", 240), ("третє —", 240), ("четверте.", 350), ("Далі!", 350)])

    def test_numbers_abbreviations_and_hyphens(self):
        parts = split_phrases("м. Київ, І. Іваненко — лікар-стоматолог. Ціна 3,14 грн; час 12:30, версія 8.3.12.")
        for expected in ["м. Київ,", "І. Іваненко —", "лікар-стоматолог.", "Ціна 3,14 грн;", "час 12:30,", "версія 8.3.12."]:
            self.assertIn(expected, [text for text, _ in parts])

    def test_stressed_abbreviations_and_repeated_punctuation(self):
        self.assertEqual(split_phrases("пр+оф. і. іван+енко, далі?! Так..."), [
            ("пр+оф. і. іван+енко,", 160), ("далі?!", 350), ("Так...", 350)])

    def test_exact_inserted_silence(self):
        text = "Перше, друге: третє — четверте. Далі!"
        rendered = []
        def render(phrase):
            rendered.append(phrase)
            return np.full(1000, 0.2, dtype=np.float32)
        audio = synthesize_phrases(text, 1000, render)
        self.assertEqual(len(rendered), 5)
        offset = 1000
        for pause in [160, 240, 240, 350]:
            self.assertTrue(np.all(audio[offset:offset + pause] == 0))
            offset += pause + 1000
        self.assertEqual(len(audio), 5990)

    def test_does_not_double_existing_silence(self):
        arrays = iter([np.r_[np.ones(100), np.zeros(200)], np.r_[np.zeros(100), np.ones(100)]])
        audio = synthesize_phrases("Перше, друге.", 1000, lambda _: next(arrays))
        self.assertEqual(len(audio), 500)

    def test_invalid_audio_is_rejected(self):
        with self.assertRaises(RuntimeError):
            synthesize_phrases("Текст.", 1000, lambda _: np.array([np.nan]))

    def test_context_prepared_once_and_pauses_not_accelerated(self):
        engine = UkrainianEngine()
        engine._rate = 1000
        calls = []
        def request(**data):
            calls.append(data)
            return {"text": data["text"]}
        class Wav:
            def getframerate(self): return 1000
            def getnchannels(self): return 1
            def getsampwidth(self): return 2
            def getnframes(self): return 1000
            def readframes(self, _): return np.full(1000, 6000, dtype="<i2").tobytes()
        text = "Перше, друге: третє — четверте. Далі!"
        with patch.object(engine, "initialize"), patch.object(engine, "_request", side_effect=request), \
             patch("backend.tts.engine_ukrainian.load_dictionary", return_value={}), \
             patch("backend.tts.engine_ukrainian.tempfile.TemporaryDirectory", return_value=nullcontext("unused")), \
             patch("backend.tts.engine_ukrainian.wave.open", side_effect=lambda *a: nullcontext(Wav())), \
             patch("backend.tts.tempo.change_tempo", side_effect=lambda audio, rate, speed: audio[:500]):
            audio = engine.synth(text, speed=1.1, punctuation_pauses={
                "uk_comma": 180, "uk_clause": 250, "uk_sentence": 400
            })
        # The slight terminal slowdown adds only a few milliseconds to speech.
        nominal = 2500 + 180 + 250 + 250 + 400
        self.assertLessEqual(nominal, len(audio))
        self.assertLessEqual(len(audio), nominal + 10)
        self.assertEqual([call["text"] for call in calls if call["op"] == "prepare"], [text])
        self.assertEqual(len([call for call in calls if call["op"] == "synth"]), 5)


if __name__ == "__main__":
    unittest.main()
