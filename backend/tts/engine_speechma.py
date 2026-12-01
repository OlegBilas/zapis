"""Speechma paid TTS API with Ukrainian Ostap and Polina voices."""

from __future__ import annotations

from io import BytesIO
import hashlib
import json
import math
import threading
import time

import httpx
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

from .engine_cloud_base import _CloudTtsEngine
from .errors import CloudTtsError
from ..config import get_settings


class SpeechmaEngine(_CloudTtsEngine):
    name = "speechma"
    language = "uk"
    sample_rate = 24000
    text_limit = 5000
    voices = ["Ostap", "Polina"]
    default_voice = "Ostap"
    API_ROOT = "https://speechma.com/api/v1"

    def __init__(self):
        self._voice_ids: dict[str, str] = {}
        self._catalog_key_fingerprint = ""
        self._catalog_lock = threading.Lock()

    def _credentials(self) -> dict[str, str]:
        api_key = get_settings().tts.speechma.api_key.strip()
        if not api_key:
            raise CloudTtsError("Додайте ключ Speechma API в налаштуваннях озвучення.")
        return {"api_key": api_key}

    def _voice_id(self, name: str, api_key: str) -> str:
        if name not in self.voices:
            raise CloudTtsError("Speechma підтримує голоси Ostap і Polina.")
        fingerprint = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
        with self._catalog_lock:
            if self._catalog_key_fingerprint != fingerprint:
                self._voice_ids.clear()
                self._catalog_key_fingerprint = fingerprint
            if name in self._voice_ids:
                return self._voice_ids[name]
            try:
                response = httpx.get(
                    f"{self.API_ROOT}/voices",
                    params={"language": "Ukrainian"},
                    headers={"X-API-Key": api_key},
                    timeout=20.0,
                )
                if response.status_code in (401, 403):
                    raise CloudTtsError("Speechma відхилив API-ключ. Перевірте його в налаштуваннях.")
                response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, dict) or payload.get("success") is False:
                    raise CloudTtsError("Speechma не повернув каталог українських голосів.")
                candidates = payload.get("voices", [])
                exact = [v for v in candidates if str(v.get("name", "")).strip().casefold() == name.casefold()]
                matches = exact or [v for v in candidates if str(v.get("name", "")).strip().casefold().startswith(name.casefold())]
                if not matches:
                    raise CloudTtsError(f"Голос Speechma {name} не знайдений у каталозі українських голосів.")
                voice_id = str(matches[0].get("voice_id", "")).strip()
                if not voice_id:
                    raise CloudTtsError(f"Speechma не повернув ідентифікатор голосу {name}.")
                self._voice_ids[name] = voice_id
                return voice_id
            except CloudTtsError:
                raise
            except (httpx.HTTPError, ValueError, TypeError) as exc:
                raise CloudTtsError(f"Не вдалося завантажити каталог голосів Speechma: {exc}") from exc

    def _build_request(self, text: str, voice: str, creds: dict[str, str]):
        voice_id = self._voice_id(voice, creds["api_key"])
        payload = json.dumps({"text": text, "voice": voice_id}, ensure_ascii=False).encode("utf-8")
        return (
            f"{self.API_ROOT}/tts",
            {"X-API-Key": creds["api_key"], "Content-Type": "application/json"},
            payload,
            "mp3",
        )

    def _post(self, url, headers, body, decode_fmt) -> np.ndarray:
        last_error = "невідома помилка"
        for attempt in range(3):
            try:
                response = httpx.post(url, headers=headers, content=bytes(body), timeout=90.0)
            except httpx.HTTPError as exc:
                last_error = str(exc)
                time.sleep(0.5 * (2 ** attempt))
                continue
            if response.status_code in (401, 403):
                raise CloudTtsError("Speechma відхилив API-ключ. Перевірте його в налаштуваннях.")
            if response.status_code == 429:
                try:
                    last_error = str(response.json().get("error", "перевищено ліміт Speechma"))
                except ValueError:
                    last_error = "перевищено ліміт Speechma"
                if attempt < 2:
                    time.sleep(0.5 * (2 ** attempt))
                    continue
                raise CloudTtsError(f"Speechma: {last_error}")
            if response.status_code >= 500:
                last_error = f"HTTP {response.status_code}"
                time.sleep(0.5 * (2 ** attempt))
                continue
            if response.status_code >= 400:
                try:
                    last_error = str(response.json().get("error", f"HTTP {response.status_code}"))
                except ValueError:
                    last_error = f"HTTP {response.status_code}"
                raise CloudTtsError(f"Speechma: {last_error}")
            try:
                audio, source_rate = sf.read(BytesIO(response.content), dtype="float32", always_2d=False)
            except Exception as exc:  # noqa: BLE001
                raise CloudTtsError(f"Не вдалося декодувати аудіо Speechma: {exc}") from exc
            if audio.ndim > 1:
                audio = audio.mean(axis=1)
            if source_rate != self.sample_rate:
                divisor = math.gcd(int(source_rate), self.sample_rate)
                audio = resample_poly(audio, self.sample_rate // divisor, int(source_rate) // divisor)
            return np.asarray(audio, dtype=np.float32)
        raise CloudTtsError(f"Speechma недоступний після повторних спроб: {last_error}")


_engine: SpeechmaEngine | None = None
_lock = threading.Lock()


def get_engine(device: str = "cpu") -> SpeechmaEngine:
    """Return the Speechma API singleton; ``device`` is unused."""
    global _engine
    with _lock:
        if _engine is None:
            _engine = SpeechmaEngine()
        return _engine
