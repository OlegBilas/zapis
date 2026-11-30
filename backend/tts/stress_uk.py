"""Apply user pronunciation overrides without replacing explicit accents."""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

ACUTE = "\u0301"
_WORD = re.compile(r"[А-Яа-яІіЇїЄєҐґ\u0301]+(?:['’ʼ-][А-Яа-яІіЇїЄєҐґ\u0301]+)*")


def load_dictionary(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("Ukrainian stress dictionary must be a JSON object")
    return validate_dictionary(data)


def validate_dictionary(data):
    if not isinstance(data, dict):
        raise ValueError('Dictionary must be a JSON object')
    result = {}
    for key, value in data.items():
        if not isinstance(value, str):
            raise ValueError(f"Invalid pronunciation for {key}")
        key = unicodedata.normalize("NFC", key).casefold()
        value = unicodedata.normalize("NFC", value)
        if not _WORD.fullmatch(key) or value.count(ACUTE) != 1 or value.replace(ACUTE, "").casefold() != key:
            raise ValueError(f"Invalid stress override for {key}")
        pos = value.index(ACUTE)
        if not pos or value[pos - 1].lower() not in "аеєиіїоуюя":
            raise ValueError(f"Stress must follow a vowel: {key}")
        result[key] = value.lower()
    return result


def apply_dictionary(text: str, dictionary: dict[str, str]) -> str:
    def replace(match):
        word = match.group()
        if ACUTE in word:
            return word
        value = dictionary.get(word.casefold())
        if value is None:
            return word
        if word.isupper():
            return value.upper()
        if word[0].isupper():
            return value[0].upper() + value[1:]
        return value
    return _WORD.sub(replace, unicodedata.normalize("NFC", text))


def save_dictionary(path: Path, data: dict) -> dict:
    import tempfile
    validated = validate_dictionary(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / "dictionary.json"
        staged.write_text(json.dumps(validated, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        staged.replace(path)
    return validated
