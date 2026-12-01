r"""Читання тексту книги чи презентації з .txt / .rtf / .pptx.

Русские .txt часто приходят в cp1251 — поэтому детектим кодировку перебором,
без внешних зависимостей (charset-normalizer в проект не тянем).

RTF (.rtf) разбираем своим компактным стриппером — иначе сырая разметка
({\rtf1\ansi...}, таблицы шрифтов, по \uNNNN? на каждую букву) уходила прямо в
синтез/LLM-нормализацию: модель захлёбывалась мусором, прогресса не было,
память на длинном файле уходила в OOM. Внешний striprtf не подключаем, чтобы не
тащить лишнюю зависимость в сборку Zapis.exe.
"""

from __future__ import annotations

import io
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
import zlib

_ENCODINGS = ("utf-8-sig", "utf-8", "cp1251", "koi8-r", "cp866", "latin-1")


def decode_book(
    data: bytes,
    filename: str | None = None,
    pptx_include_notes: list[int] | None = None,
    pptx_notes: dict[str, str] | None = None,
    pptx_slide_texts: dict[str, str] | None = None,
) -> str:
    """Extract readable text from TXT, RTF, or PPTX.

    RTF is detected by signature; PPTX is selected by its file extension.
    """
    if filename and filename.lower().endswith(".pptx"):
        return compose_pptx_text(decode_pptx(data), pptx_include_notes, pptx_notes, slide_sections=True, text_overrides=pptx_slide_texts)
    if _looks_like_rtf(data):
        return _normalize_newlines(decode_rtf(data))
    return decode_txt(data)


def _looks_like_rtf(data: bytes) -> bool:
    return data.lstrip()[:6].lower().startswith(b"{\\rtf")


def decode_txt(data: bytes) -> str:
    """Декодирует байты .txt, перебирая типичные для русского кодировки."""
    for enc in _ENCODINGS:
        try:
            return _normalize_newlines(data.decode(enc))
        except UnicodeDecodeError:
            continue
    # latin-1 не бросает UnicodeDecodeError, но на всякий случай — с заменой.
    return _normalize_newlines(data.decode("utf-8", errors="replace"))


def _normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


# --- RTF ---------------------------------------------------------------------

# Группы-«назначения», текст которых не относится к телу документа и должен быть
# отброшен целиком (таблицы шрифтов/цветов/стилей, метаданные, картинки и т.п.).
_RTF_DESTINATIONS = frozenset((
    "fonttbl", "colortbl", "stylesheet", "listtable", "listoverridetable",
    "info", "title", "subject", "author", "keywords", "comment", "operator",
    "company", "manager", "category", "generator", "doccomm", "creatim",
    "revtim", "printim", "buptim", "filetbl", "rsidtbl", "xmlnstbl",
    "themedata", "colorschememapping", "latentstyles", "datastore",
    "pict", "object", "objdata", "header", "footer", "headerl", "headerr",
    "headerf", "footerl", "footerr", "footerf", "footnote", "annotation",
    "field", "fldinst", "datafield", "shppict", "nonshppict", "panose",
    "falt", "atnid", "atnauthor", "bkmkstart", "bkmkend", "mmath",
))

# Управляющие слова, которые порождают конкретный символ/перенос.
_RTF_SPECIAL = {
    # \par/\sect/\page завершают абзац → разделитель \n\n, по которому чанкер
    # ставит паузы между абзацами; \line — мягкий перенос внутри абзаца.
    "par": "\n\n", "sect": "\n\n", "page": "\n\n", "line": "\n",
    "tab": "\t", "cell": " ", "row": "\n\n", "lbr": "\n",
    "emdash": "—", "endash": "–",
    "lquote": "‘", "rquote": "’",
    "ldblquote": "“", "rdblquote": "”",
    "bullet": "•", "enspace": " ", "emspace": " ", "qmspace": " ",
}

_RTF_TOKEN = re.compile(
    r"\\([a-z]{1,32})(-?\d{1,10})?[ ]?"  # 1,2: управляющее слово (+ числовой аргумент)
    r"|\\'([0-9a-fA-F]{2})"               # 3: \'XX — байт в текущей кодовой странице
    r"|\\([^a-zA-Z])"                     # 4: \X — экранированный спецсимвол
    r"|([{}])"                            # 5: скобка группы
    r"|[\r\n]+"                           # переносы внутри RTF игнорируем
    r"|(.)",                              # 6: обычный символ
    re.DOTALL,
)

# \ansicpgNNNN → python-кодек для \'XX и обычных байтов.
_CODEPAGE = {
    "1251": "cp1251", "1252": "cp1252", "1250": "cp1250",
    "866": "cp866", "10007": "mac-cyrillic", "65001": "utf-8",
}


def _rtf_codec(head: str) -> str:
    m = re.search(r"\\ansicpg(\d+)", head)
    if m and m.group(1) in _CODEPAGE:
        return _CODEPAGE[m.group(1)]
    # Кириллический RTF без явной cpg почти всегда cp1251.
    return "cp1251"


def decode_rtf(data: bytes) -> str:
    """Извлекает текст из RTF (без внешних зависимостей).

    Реализация — компактный конечный автомат поверх RTF-спецификации:
    обрабатывает группы и игнорируемые назначения ({\\*...}), \\ucN/\\uNNNN,
    \\'XX в кодовой странице из \\ansicpg, \\par/\\line → переносы.
    """
    text = data.decode("latin-1")  # RTF — 7-битный ASCII-каркас; байты >127 даёт \'XX
    codec = _rtf_codec(text[:512])

    out: list[str] = []
    # стек хранит (ucskip, ignorable) на момент входа в группу
    stack: list[tuple[int, bool]] = []
    ignorable = False  # внутри игнорируемого назначения
    ucskip = 1         # сколько символов пропустить после \uNNNN (из \ucN)
    curskip = 0        # счётчик «съедаемых» fallback-символов после \u

    for m in _RTF_TOKEN.finditer(text):
        word, arg, hexc, char, brace, tchar = m.groups()
        if brace:
            curskip = 0
            if brace == "{":
                stack.append((ucskip, ignorable))
            elif stack:
                ucskip, ignorable = stack.pop()
        elif char is not None:        # \X
            curskip = 0
            if char == "~":
                if not ignorable:
                    out.append(" ")
            elif char in "{}\\":
                if not ignorable:
                    out.append(char)
            elif char == "*":
                ignorable = True
            elif char in "\r\n":
                if not ignorable:
                    out.append("\n")
        elif word is not None:        # \word или \word123
            curskip = 0
            if word in _RTF_DESTINATIONS:
                ignorable = True
            elif word == "uc":
                ucskip = int(arg) if arg else 1
            elif word == "u":
                if not ignorable:
                    c = int(arg)
                    if c < 0:
                        c += 0x10000
                    out.append(chr(c))
                curskip = ucskip
            elif not ignorable and word in _RTF_SPECIAL:
                out.append(_RTF_SPECIAL[word])
            # прочие управляющие слова (форматирование) молча отбрасываем
        elif hexc is not None:        # \'XX
            if curskip > 0:
                curskip -= 1
            elif not ignorable:
                out.append(bytes([int(hexc, 16)]).decode(codec, errors="replace"))
        elif tchar is not None:       # обычный символ
            if curskip > 0:
                curskip -= 1
            elif not ignorable:
                out.append(tchar)

    # RTF не различает мягкий перенос абзаца и «новую строку»; схлопываем
    # подряд идущие \par в разделитель абзацев, который понимает чанкер.
    result = "".join(out)
    result = re.sub(r"[ \t]+\n", "\n", result)
    result = re.sub(r"\n{2,}", "\n\n", result)
    return result.strip()


_P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
_A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
_R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_PPTX_NS = {"p": _P_NS, "a": _A_NS}
_PPTX_READ_ERRORS = (ET.ParseError, zipfile.BadZipFile, zlib.error, EOFError, RuntimeError)


def _pptx_relationships(archive: zipfile.ZipFile, source_part: str) -> dict[str, dict[str, str]]:
    rels_part = posixpath.join(
        posixpath.dirname(source_part), "_rels", posixpath.basename(source_part) + ".rels"
    )
    try:
        root = ET.fromstring(archive.read(rels_part))
    except KeyError:
        return {}
    except _PPTX_READ_ERRORS as exc:
        raise ValueError("У PPTX пошкоджено список зв’язків між слайдами.") from exc
    return {
        relation.get("Id", ""): {
            "type": relation.get("Type", ""),
            "target": relation.get("Target", ""),
            "mode": relation.get("TargetMode", ""),
        }
        for relation in root.findall(f"{{{_REL_NS}}}Relationship")
    }


def _pptx_target(source_part: str, target: str) -> str:
    if target.startswith("/"):
        return posixpath.normpath(target.lstrip("/"))
    return posixpath.normpath(posixpath.join(posixpath.dirname(source_part), target))


def _paragraphs_text(root: ET.Element) -> str:
    paragraphs = []
    for paragraph in root.findall(".//a:p", _PPTX_NS):
        text = "".join(run.text or "" for run in paragraph.findall(".//a:t", _PPTX_NS)).strip()
        if text:
            paragraphs.append(text)
    return "\n".join(paragraphs)


def _pptx_notes_text(xml: bytes) -> str:
    root = ET.fromstring(xml)
    paragraphs = []
    for shape in root.findall(".//p:sp", _PPTX_NS):
        placeholder = shape.find("./p:nvSpPr/p:nvPr/p:ph", _PPTX_NS)
        placeholder_type = placeholder.get("type") if placeholder is not None else None
        if placeholder_type not in (None, "body"):
            continue
        text_body = shape.find("p:txBody", _PPTX_NS)
        if text_body is None:
            continue
        text = _paragraphs_text(text_body).strip()
        if text:
            paragraphs.append(text)
    return "\n".join(paragraphs)


def decode_pptx(data: bytes) -> list[dict[str, str | int]]:
    """Return slide text and speaker notes in the presentation's display order."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ValueError("Файл не є коректною презентацією PowerPoint (.pptx).") from exc

    with archive:
        presentation_part = "ppt/presentation.xml"
        try:
            presentation = ET.fromstring(archive.read(presentation_part))
        except (KeyError, ET.ParseError, zipfile.BadZipFile, zlib.error, EOFError, RuntimeError) as exc:
            raise ValueError("У PPTX не знайдено коректний список слайдів.") from exc

        relationships = _pptx_relationships(archive, presentation_part)
        slide_ids = presentation.findall(".//p:sldId", _PPTX_NS)
        if not slide_ids:
            raise ValueError("У презентації немає слайдів.")

        slides = []
        for number, slide_id in enumerate(slide_ids, 1):
            relation = relationships.get(slide_id.get(f"{{{_R_NS}}}id", ""), {})
            if not relation.get("target") or not relation.get("type", "").endswith("/slide"):
                raise ValueError(f"Не вдалося знайти файл слайда {number} у PPTX.")
            slide_part = _pptx_target(presentation_part, relation["target"])
            try:
                slide_xml = archive.read(slide_part)
                slide_root = ET.fromstring(slide_xml)
            except (KeyError, ET.ParseError, zipfile.BadZipFile, zlib.error, EOFError, RuntimeError) as exc:
                raise ValueError(f"Не вдалося прочитати слайд {number} у PPTX.") from exc

            notes = ""
            for note_relation in _pptx_relationships(archive, slide_part).values():
                if note_relation["mode"] != "External" and note_relation["type"].endswith("/notesSlide"):
                    notes_part = _pptx_target(slide_part, note_relation["target"])
                    try:
                        notes = _pptx_notes_text(archive.read(notes_part))
                    except (KeyError, ET.ParseError, zipfile.BadZipFile, zlib.error, EOFError, RuntimeError) as exc:
                        raise ValueError(f"Не вдалося прочитати нотатки до слайда {number}.") from exc
                    break

            slides.append({"number": number, "text": _paragraphs_text(slide_root), "notes": notes})
        return slides


def compose_pptx_text(
    slides: list[dict[str, str | int]], include_notes: list[int] | None = None,
    notes_overrides: dict[str, str] | None = None,
    slide_sections: bool = False,
    text_overrides: dict[str, str] | None = None,
) -> str:
    """Join each slide's text and, when selected, its speaker notes."""
    allowed = {str(slide["number"]) for slide in slides}
    for overrides, label in ((notes_overrides, "notes"), (text_overrides, "text")):
        if overrides is not None and (not isinstance(overrides, dict) or any(
            key not in allowed or not isinstance(value, str) for key, value in overrides.items()
        )):
            raise ValueError(f"Invalid slide {label} overrides")
    selected = None if include_notes is None else {
        number for number in include_notes if type(number) is int
    }
    content = []
    for slide in slides:
        number = slide.get("number")
        parts = [str((text_overrides or {}).get(str(number), slide.get("text", ""))).strip()]
        notes = str((notes_overrides or {}).get(str(number), slide.get("notes", ""))).strip()
        if notes and (selected is None or number in selected):
            parts.append(notes)
        combined = "\n\n".join(part for part in parts if part)
        if combined:
            content.append((f"# Слайд {number}\n\n" if slide_sections else "") + combined)
    return "\n\n".join(content)
