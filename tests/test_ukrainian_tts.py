import pytest
from backend.tts.normalize_uk import normalize_text
from backend.tts.stress_uk import apply_dictionary, load_dictionary
from backend.tts.factory import get_engine


def test_factory():
    engine = get_engine("ukrainian_tts")
    assert engine.name == "ukrainian_tts"
    assert not engine.accepts_accent_marks
    assert "oleksa" in engine.list_speakers()


def test_normalization():
    assert normalize_text("BAS, ТТН, 25 км, 11 кг") == "бас, те те ен, 25 кілометрів, 11 кілограмів"
    assert normalize_text("8.3.12") == "8 крапка 3 крапка 12"


def test_stress(tmp_path):
    path = tmp_path / "stress_uk.json"
    path.write_text('{"слово":"сло́во"}', encoding="utf-8")
    dictionary = load_dictionary(path)
    assert apply_dictionary("Слово, слово, словó, слово́", dictionary).startswith("Сло́во, сло́во")
    assert apply_dictionary("слово́", dictionary) == "слово́"


def test_invalid_dictionary(tmp_path):
    path = tmp_path / "stress_uk.json"
    path.write_text('{"слово":"сл́ово"}', encoding="utf-8")
    with pytest.raises(ValueError):
        load_dictionary(path)
