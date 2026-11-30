"""Conservative Ukrainian speech preparation; upstream handles general numbers."""
from __future__ import annotations

import re
import unicodedata

_ABBREVIATIONS = {
    "BAS": "бас", "ТТН": "те те ен", "ПДВ": "пе де ве",
    "ЄДРПОУ": "є де ер пе о у", "1С": "один ес", "1C": "один ес",
}
_UNITS = {
    "км": ("кілометр", "кілометри", "кілометрів"),
    "кг": ("кілограм", "кілограми", "кілограмів"),
    "л": ("літр", "літри", "літрів"),
    "га": ("гектар", "гектари", "гектарів"),
}


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("’", "'").replace("ʼ", "'")
    for key, value in _ABBREVIATIONS.items():
        text = re.sub(r"(?<!\w)" + re.escape(key) + r"(?!\w)", value, text)
    def unit(match):
        number, symbol = match.groups()
        n = int(number)
        form = 2 if 11 <= n % 100 <= 14 else 0 if n % 10 == 1 else 1 if 2 <= n % 10 <= 4 else 2
        return number + " " + _UNITS[symbol][form]
    text = re.sub(r"(?<![\w.,])([0-9]+)\s*(км|кг|л|га)(?!\w)", unit, text)
    text = re.sub(r"(?<![\w.])([0-9]+(?:\.[0-9]+){2,})(?![\w.])",
                  lambda m: m.group().replace(".", " крапка "), text)
    return text
