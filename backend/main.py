"""FastAPI: маршруты Zapis. ASR через фасад backend.asr, LLM через backend.llm."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sys
import threading
import uuid
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import formats
from . import transcripts as transcript_store
from . import tts_runs
from .asr import factory as asr_factory
from .config import get_settings, save_settings, update_settings, public_settings
from .local_secrets import protect
from .llm import (
    PRESET_KEYS,
    build_messages_for_custom,
    build_messages_for_preset,
    complete_chat,
    default_prompts,
    format_llm_user_error,
    stream_chat,
)
from .schema import Settings
from .tts import export as tts_export
from .tts import normalize_cache as tts_norm_cache
from .tts import pipeline as tts_pipeline
from .tts.engine import SPEAKERS_V4_RU
from .tts.engine_piper import PIPER_VOICES
from .tts.engine_ukrainian import SPEAKERS as UKRAINIAN_SPEAKERS
from .tts.factory import get_engine as get_tts_engine
from .tts.normalize import normalize_text as tts_normalize_text
from .tts.reader import decode_book, decode_pptx
from .marketing.routes import router as video_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("zapis")


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


FRONTEND_DIR = _base_dir() / "frontend"

app = FastAPI(title="Zapis", docs_url=None, redoc_url=None)
app.include_router(video_router)
app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR / "static")), name="static")
app.mount("/video-guide", StaticFiles(directory=str(_base_dir() / "docs/video"), check_dir=False), name="video-guide")


# Одна ASR-транскрипция (с диаризацией) за раз — см. /api/transcribe.
_transcribe_lock = threading.Lock()
# Диаризация выключена молча (пакета нет, явного запроса не было) — причину
# пишем в лог один раз за запуск, а не на каждую транскрипцию.
_diarization_unavailable_logged = False
# Смена устройства, пришедшаяся на живую транскрипцию: храним ВАЛИДИРОВАННЫЙ
# объект настроек, а не перечитываем settings.json — файл в момент применения
# мог быть битым (внешний редактор), и get_settings молча подсунул бы дефолты.
_pending_device_settings: Optional[Settings] = None


def _apply_asr_device(settings: Settings) -> Optional[bool]:
    """Прокидывает устройство из настроек в фабрику движков.

    Фабрика сама решает, менялось ли оно: при том же устройстве созданные
    движки (а с ними и прогретые модели) не сбрасываются.

    Возвращает True — устройство поменялось, False — не менялось,
    None — идёт транскрипция, движки заняты; применение ложится на
    вызывающую сторону (settings_put кладёт в _pending_device_settings,
    а finally в api_transcribe применяет после завершения).
    """
    if not _transcribe_lock.acquire(blocking=False):
        log.info("Идёт транскрипция — устройство ASR применится после её завершения")
        return None
    try:
        changed = asr_factory.set_device(
            settings.asr.device,
            {
                "gigaam": settings.asr.gigaam.device,
                "whisper": settings.asr.whisper.device,
            },
        )
    finally:
        _transcribe_lock.release()
    if changed:
        log.info(
            "Устройство ASR: общее=%s, gigaam=%s, whisper=%s — движки пересоздадутся",
            settings.asr.device, settings.asr.gigaam.device, settings.asr.whisper.device,
        )
    return changed


@app.on_event("startup")
async def _startup():
    """Регистрируем активный ASR-движок и устройство. Саму модель НЕ грузим —
    она загрузится лениво при первой транскрибации (см. api_transcribe).
    Так открытие приложения ради озвучки не вкачивает ASR-модель в память."""
    settings = get_settings()
    # Устройство — до выбора движка: оно фиксируется при создании движка.
    _apply_asr_device(settings)
    asr_factory.set_active_engine(settings.asr.engine)


@app.get("/")
async def index():
    with open(FRONTEND_DIR / "index.html", encoding="utf-8") as f:
        html = f.read()
    def version_asset(match):
        path = match.group(1)
        asset = FRONTEND_DIR / path.lstrip("/")
        try:
            stat = asset.stat()
            return f'"/{path}?v={stat.st_mtime_ns}-{stat.st_size}"'
        except OSError:
            return match.group(0)
    html = re.sub(r'"/(static/[^"?]+)"', version_asset, html)
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


@app.get("/api/health")
async def health():
    engine = asr_factory.get_active_engine()
    return {"status": "ok", "asr": engine.get_status()}


@app.get("/api/asr/status")
async def asr_status():
    return asr_factory.get_active_engine().get_status()


@app.post("/api/asr/install")
async def asr_install():
    """Устанавливает пакет gigaam с GitHub и загружает модель."""
    engine = asr_factory.get_active_engine()
    from .asr.gigaam_engine import GigaamEngine
    if not isinstance(engine, GigaamEngine):
        return JSONResponse({"error": "Текущий движок не требует установки"}, status_code=400)
    if not engine._needs_install:
        return JSONResponse({"error": "Пакет уже установлен"}, status_code=400)

    def _bg():
        try:
            engine.install_and_init()
        except Exception:
            log.exception("Ошибка установки gigaam")

    threading.Thread(target=_bg, daemon=True).start()
    return {"ok": True, "status": "installing"}


@app.get("/api/asr/engines")
async def asr_engines():
    settings = get_settings()
    out = []
    for name in asr_factory.available_engines():
        eng = asr_factory.get_engine(name)
        out.append({
            "name": name,
            "languages": eng.supported_languages(),
            "active": name == settings.asr.engine,
        })
    return {"engines": out, "active": settings.asr.engine, "language": settings.asr.language}


class SetEngineBody(BaseModel):
    engine: str
    language: Optional[str] = None


@app.post("/api/asr/engine")
async def asr_set_engine(body: SetEngineBody):
    try:
        asr_factory.set_active_engine(body.engine)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    patch: dict = {"asr": {"engine": body.engine}}
    if body.language:
        patch["asr"]["language"] = body.language
    update_settings(patch)
    # Модель не прогреваем — загрузится лениво при первой транскрибации.
    return {"ok": True, "status": asr_factory.get_active_engine().get_status()}


def _diarize_result(
    result: dict,
    data: bytes,
    filename: str,
    num_speakers: Optional[int] = None,
) -> tuple[dict, Optional[str]]:
    """Размечает готовую расшифровку по говорящим.

    Сбой диаризации не должен стоить пользователю всей расшифровки — она уже
    посчитана и стоила минут работы. Поэтому текст возвращаем как есть, а
    причину отдаём отдельным предупреждением: молча отдать расшифровку без
    подписей нельзя, отсутствие подписей видно сразу и выглядит как баг.
    """
    from .asr import diarize as diarization
    from .asr.base import decode_audio_bytes

    d = get_settings().asr.diarization
    try:
        eng = diarization.get_diarizer(
            d.embedding_model, d.num_threads, d.window_shift_ratio,
        )
        ext = filename.rsplit(".", maxsplit=1)[-1] if "." in filename else "wav"
        # Второе декодирование того же файла (первое было внутри ASR-движка):
        # пара секунд на часовой записи против переделки интерфейса движков
        # ради необязательной функции. Важно, что оно ПОСЛЕ транскрибации —
        # два float32-буфера по 230 МБ рядом на 8 ГБ ни к чему.
        pcm = decode_audio_bytes(data, ext)
        want = d.num_speakers if num_speakers is None else num_speakers
        try:
            turns = eng.diarize(pcm, num_speakers=want or 0, threshold=d.threshold)
        finally:
            del pcm
        if not turns:
            return result, "Диаризация не нашла реплик — текст остался без подписей."
        return formats.apply_speakers(result, turns), None
    except Exception as exc:  # noqa: BLE001 — расшифровку отдаём в любом случае
        log.exception("Диаризация не удалась")
        return result, f"Расшифровка готова, но говорящих определить не удалось: {exc}"


@app.post("/api/transcribe")
async def api_transcribe(
    file: UploadFile = File(...),
    engine: Optional[str] = None,
    language: Optional[str] = None,
    diarize: Optional[bool] = None,
    speakers: Optional[int] = None,
):
    # Одна транскрипция за раз: параллельный запрос (второе окно, API-клиент)
    # после смены устройства получил бы новый движок и загрузил модель второй
    # раз — две модели в памяти одновременно. UI и так блокирует свою кнопку.
    if not _transcribe_lock.acquire(blocking=False):
        return JSONResponse(
            {"error": "Транскрипция уже идёт — дождитесь её завершения"},
            status_code=409,
        )
    try:
        data = await file.read()
        if not data:
            return JSONResponse({"error": "Файл пустой"}, status_code=400)

        settings = get_settings()
        engine_name = engine or settings.asr.engine
        lang = language or settings.asr.language

        eng = asr_factory.get_engine(engine_name)
        if engine_name == "whisper":
            # Размер модели задаём ДО загрузки; сама initialize() выполнится
            # лениво внутри transcribe() в рабочем потоке, не блокируя loop.
            from .asr.whisper_engine import WhisperEngine
            if isinstance(eng, WhisperEngine):
                eng.set_model_size(settings.asr.whisper.model)
                eng.set_cpu_threads(settings.asr.whisper.cpu_threads)

        # ASR — CPU/GPU-bound, выносим в thread (там же ленивая инициализация)
        result = await asyncio.to_thread(eng.transcribe, data, file.filename, lang)

        warning: Optional[str] = None
        if diarize is not None:
            want_diarization = bool(diarize)
            explicit_diarization = True
        elif speakers is not None:
            # speakers=N без diarize — тоже явный запрос подписей (API-клиент;
            # фронт так не шлёт). Молчать здесь нельзя — просили же.
            want_diarization = True
            explicit_diarization = True
        else:
            want_diarization = settings.asr.diarization.enabled
            explicit_diarization = False
        if want_diarization:
            from .asr import diarize as diarization_module
            # Пакета нет, а явного запроса не было (UI галочку не показывал
            # и параметр не слал) — пропускаем молча, не предупреждением на
            # каждой транскрипции. Причину пишем в лог один раз за запуск:
            # «пакет выпал из сборки» иначе неотличимо от «диаризация прошла».
            if not explicit_diarization and not diarization_module.is_available():
                global _diarization_unavailable_logged
                if not _diarization_unavailable_logged:
                    _diarization_unavailable_logged = True
                    log.warning(
                        "Диаризация включена в настройках, но пакет sherpa-onnx "
                        "недоступен — расшифровка идёт без подписей говорящих. "
                        "%s",
                        diarization_module.INSTALL_HINT,
                    )
                want_diarization = False
        if want_diarization:
            result, warning = await asyncio.to_thread(
                _diarize_result, result, data, file.filename, speakers,
            )

        payload: dict = {"ok": True, "result": result}
        if warning:
            payload["warning"] = warning
        return payload
    except Exception as e:
        log.exception("Transcription failed")
        return JSONResponse({"error": str(e)}, status_code=500)
    finally:
        _transcribe_lock.release()
        # Устройство могли сменить в настройках, пока шла транскрипция: тогда
        # settings_put отложил применение (движки были заняты). Применяем
        # сохранённый объект — без перечитывания settings.json (см. причину
        # у объявления _pending_device_settings).
        global _pending_device_settings
        pending = _pending_device_settings
        _pending_device_settings = None
        if pending is not None:
            try:
                _apply_asr_device(pending)
            except Exception:
                log.exception("Не удалось применить устройство ASR после транскрипции")


# ---------- Диаризация (кто говорит) ----------


@app.get("/api/asr/diarization")
async def diarization_status():
    from .asr import diarize as diarization

    d = get_settings().asr.diarization
    # get_diarizer синхронизирует настройки с синглтоном и берёт его лок; тот
    # же лок diarize() держит минуты на длинной записи. В event loop ждать
    # нельзя — заморозился бы весь интерфейс, уводим в поток.
    eng = await asyncio.to_thread(
        diarization.get_diarizer,
        d.embedding_model, d.num_threads, d.window_shift_ratio,
    )
    return {
        # Пакета может не быть: запуск из исходников без установки зависимостей
        # или старая сборка. UI в этом случае показывает подсказку, а не галочку.
        "available": diarization.is_available(),
        "enabled": d.enabled,
        "num_speakers": d.num_speakers,
        "threshold": d.threshold,
        "embedding_model": d.embedding_model,
        "window_shift_ratio": d.window_shift_ratio,
        "models": diarization.EMBEDDING_MODELS,
        "models_ready": eng.models_ready(),
        "status": eng.get_status(),
        "install_hint": diarization.INSTALL_HINT,
    }


@app.post("/api/asr/diarization/download")
async def diarization_download():
    """Качает модели заранее — по кнопке при включении диаризации, чтобы 34 МБ
    не выкачивались посреди первой транскрибации."""
    from .asr import diarize as diarization

    if not diarization.is_available():
        return JSONResponse({"error": diarization.INSTALL_HINT}, status_code=400)

    d = get_settings().asr.diarization
    # Тот же лок, что и в GET выше: захватываем в потоке, не в event loop.
    eng = await asyncio.to_thread(
        diarization.get_diarizer,
        d.embedding_model, d.num_threads, d.window_shift_ratio,
    )
    if eng.models_ready():
        return {"ok": True, "status": "ready"}

    # Повторный клик после неудачи (не было сети) должен реально пробовать
    # снова: initialize() с уже выставленной ошибкой молча выходит.
    eng.reset_error()

    def _bg():
        try:
            eng.initialize()
        except Exception:
            log.exception("Ошибка загрузки моделей диаризации")

    threading.Thread(target=_bg, daemon=True).start()
    return {"ok": True, "status": "downloading"}


# ---------- LLM ----------


class GenerateRequest(BaseModel):
    preset: Optional[str] = None
    custom_prompt: Optional[str] = None
    transcript: str = ""
    segments: list = Field(default_factory=list)


@app.post("/api/llm/generate")
async def llm_generate(req: GenerateRequest):
    """SSE-стриминг ответа LLM. Поддерживает 4 пресета и custom-сценарий."""
    try:
        if req.preset:
            if req.preset not in PRESET_KEYS:
                return JSONResponse({"error": f"Неизвестный пресет: {req.preset}"}, status_code=400)
            messages = build_messages_for_preset(req.preset, req.transcript, req.segments)
        elif req.custom_prompt:
            if not req.transcript.strip():
                return JSONResponse({"error": "Транскрипт пустой"}, status_code=400)
            messages = build_messages_for_custom(req.transcript, req.custom_prompt)
        else:
            return JSONResponse({"error": "Нужен preset или custom_prompt"}, status_code=400)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=400)

    async def event_source():
        try:
            async for token in stream_chat(messages):
                yield f"data: {json.dumps({'token': token}, ensure_ascii=False)}\n\n"
            yield "data: " + json.dumps({"done": True}) + "\n\n"
        except Exception as exc:
            log.warning("LLM stream failed: %s", exc)
            err = format_llm_user_error(exc)
            yield "data: " + json.dumps({"error": err}, ensure_ascii=False) + "\n\n"

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/llm/profiles")
async def llm_get_profiles():
    s = get_settings()
    return {
        "profiles": public_settings(s)["llm"]["profiles"],
        "temperature": s.llm.temperature,
        "max_tokens": s.llm.max_tokens,
    }


class ProfilesPayload(BaseModel):
    profiles: list[dict]
    temperature: Optional[float] = None
    max_tokens: Optional[int] = None


@app.put("/api/llm/profiles")
async def llm_put_profiles(body: ProfilesPayload):
    patch: dict = {"llm": {"profiles": body.profiles}}
    if body.temperature is not None:
        patch["llm"]["temperature"] = body.temperature
    if body.max_tokens is not None:
        patch["llm"]["max_tokens"] = body.max_tokens
    new_settings = update_settings(patch)
    return {"ok": True, "profiles": public_settings(new_settings)["llm"]["profiles"]}


# ---------- Prompts ----------


@app.get("/api/prompts")
async def prompts_get():
    s = get_settings().prompts
    return {
        "current": s.model_dump(),
        "defaults": default_prompts(),
    }


class PromptsPayload(BaseModel):
    prompts: dict


@app.put("/api/prompts")
async def prompts_put(body: PromptsPayload):
    new_settings = update_settings({"prompts": body.prompts})
    return {"ok": True, "prompts": new_settings.prompts.model_dump()}


# ---------- Settings (общие) ----------


@app.get("/api/settings")
async def settings_get():
    return public_settings()


@app.put("/api/settings")
async def settings_put(request: Request):
    body = await request.json()
    if not isinstance(body, dict):
        return JSONResponse({"error": "Ожидается объект"}, status_code=400)
    try:
        new_settings = update_settings(body)
        if not new_settings.asr.diarization.enabled:
            # Выключили диаризацию — освобождаем её ONNX-сессии, а не ждём
            # перезапуска приложения.
            from .asr import diarize as diarization

            diarization.unload()
        # Устройство применяем сразу: раньше смена CPU/GPU требовала
        # перезапуска приложения, хотя размер модели Whisper подхватывался на
        # лету. Прогретую модель это не роняет — движки пересоздаются только
        # при реальном изменении устройства. Идёт транскрипция — применение
        # отложим: движки заняты, применим валидированный объект после
        # завершения (finally в api_transcribe).
        global _pending_device_settings
        if _apply_asr_device(new_settings) is None:
            _pending_device_settings = new_settings
        return {"ok": True, "settings": public_settings(new_settings)}
    except Exception as e:
        return JSONResponse({"error": "Не вдалося зберегти налаштування. Перевірте поля та локальне сховище ключів."}, status_code=400)


# Обратная совместимость со старым клиентом, который посылал POST /api/settings.
@app.post("/api/settings")
async def settings_post(request: Request):
    return await settings_put(request)


# ---------- Transcripts (сохранённые расшифровки) ----------


@app.get("/api/transcripts")
async def transcripts_list():
    return {"transcripts": transcript_store.list_transcripts()}


@app.get("/api/transcripts/{tid}")
async def transcripts_get(tid: str):
    try:
        rec = transcript_store.get_transcript(tid)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    if rec is None:
        return JSONResponse({"error": "Расшифровка не найдена"}, status_code=404)
    return rec


class CreateTranscriptBody(BaseModel):
    name: str = ""
    source: str = ""
    engine: str = ""
    language: str = ""
    result: dict
    ai_blocks: list = Field(default_factory=list)


@app.post("/api/transcripts")
async def transcripts_create(body: CreateTranscriptBody):
    rec = transcript_store.create_transcript(
        name=body.name or "Без названия",
        source=body.source,
        engine=body.engine,
        language=body.language,
        result=body.result,
        ai_blocks=body.ai_blocks,
    )
    return {"ok": True, "transcript": rec}


class UpdateTranscriptBody(BaseModel):
    name: Optional[str] = None
    ai_blocks: Optional[list] = None


@app.put("/api/transcripts/{tid}")
async def transcripts_update(tid: str, body: UpdateTranscriptBody):
    patch: dict = {}
    if body.name is not None:
        patch["name"] = body.name
    if body.ai_blocks is not None:
        patch["ai_blocks"] = body.ai_blocks
    try:
        rec = transcript_store.update_transcript(tid, patch)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    if rec is None:
        return JSONResponse({"error": "Расшифровка не найдена"}, status_code=404)
    return {"ok": True, "transcript": rec}


@app.delete("/api/transcripts/{tid}")
async def transcripts_delete(tid: str):
    try:
        ok = transcript_store.delete_transcript(tid)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    if not ok:
        return JSONResponse({"error": "Расшифровка не найдена"}, status_code=404)
    return {"ok": True}


# ---------- Export ----------


@app.post("/api/export/{fmt}")
async def api_export(fmt: str, request: Request):
    """Экспорт расшифровки. JSON результата — в теле POST-запроса."""
    try:
        result = await request.json()

        if fmt == "txt":
            content = formats.format_txt(result)
            media = "text/plain"
            filename = "transcript.txt"
        elif fmt == "srt":
            content = formats.format_srt(result)
            media = "text/plain"
            filename = "subtitles.srt"
        elif fmt == "vtt":
            content = formats.format_vtt(result)
            media = "text/vtt"
            filename = "subtitles.vtt"
        else:
            return JSONResponse({"error": "Неизвестный формат"}, status_code=400)

        return StreamingResponse(
            iter([content]),
            media_type=media,
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )
    except Exception as e:
        log.exception("Export failed")
        return JSONResponse({"error": str(e)}, status_code=500)


# ---------- TTS (озвучивание текста → аудиокнига) ----------


DEFAULT_TTS_NORMALIZE_SYSTEM = (
    "Ты — нормализатор русского текста для синтеза речи (TTS). Перепиши текст так, "
    "чтобы его можно было произнести вслух, НЕ меняя смысл и ничего не сокращая:\n"
    "— числа, года, даты, римские цифры — словами в правильном падеже по контексту;\n"
    "— сокращения раскрывай полностью (т.е.→то есть, и т.д.→и так далее, "
    "г.→год или город по смыслу);\n"
    "— иностранные имена и названия — русской транскрипцией;\n"
    "— единицы измерения и символы (%, №, §) — словами.\n"
    "Не добавляй пояснений, заголовков и кавычек. Верни ТОЛЬКО переписанный текст, "
    "сохранив разбиение на абзацы."
)

_PARA_SPLIT_RE = re.compile(r"\n\s*\n")


def _audiobooks_dir() -> Path:
    base = (
        Path(sys.executable).resolve().parent
        if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parent.parent
    )
    d = base / "audiobooks"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _iter_text_windows(text: str, max_chars: int = 1500):
    """Окна из целых абзацев ≤ max_chars — чтобы LLM-вызов не был огромным."""
    buf = ""
    for para in _PARA_SPLIT_RE.split(text):
        para = para.strip()
        if not para:
            continue
        if len(para) > max_chars:
            if buf:
                yield buf
                buf = ""
            yield para  # один большой абзац — отдаём как есть
            continue
        if buf and len(buf) + 2 + len(para) > max_chars:
            yield buf
            buf = para
        else:
            buf = f"{buf}\n\n{para}" if buf else para
    if buf:
        yield buf


def _llm_signature() -> str:
    """Сигнатура активной LLM-конфигурации для ключа кэша нормализации.

    Включает провайдеров, base_url и список моделей по профилям — при смене
    модели кэш инвалидируется. temperature не учитываем: нормализацию всегда
    зовём с temperature=0."""
    s = get_settings().llm
    parts = []
    for p in s.profiles:
        url = (p.base_url or s.base_url or "").strip().rstrip("/")
        models = ",".join(m.strip() for m in p.models if m.strip())
        parts.append(f"{p.api_provider}|{url}|{models}")
    return "\n".join(parts)


def _build_tts_normalizer(language: str = "ru"):
    """Async-нормализатор через LLM с откатом на rule-based и защитой от отсебятины.

    Результаты модели кэшируются на диске (см. normalize_cache): повторная
    озвучка того же текста при тех же промпте/модели не дёргает LLM заново."""
    sys_prompt = (get_settings().prompts.tts_normalize.system or "").strip() or DEFAULT_TTS_NORMALIZE_SYSTEM
    fallback = tts_normalize_text
    if language == "uk":
        from .tts.normalize_uk import normalize_text as normalize_uk
        fallback = normalize_uk
        sys_prompt += "\nПідготуйте український текст до озвучення: розкрийте числа та скорочення українською. Не перекладайте іншою мовою, не додавайте пояснень, не змінюйте зміст і збережіть усі ручні позначки наголосу U+0301 у відповідних словах."
    signature = f"{language}\x00{sys_prompt}\x00{_llm_signature()}"

    async def _normalize(text: str) -> str:
        text = (text or "").strip()
        if not text:
            return text
        out_windows: list[str] = []
        for window in _iter_text_windows(text):
            cached = tts_norm_cache.get(window, signature)
            if cached is not None:
                out_windows.append(cached)
                continue
            try:
                messages = [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": window},
                ]
                result = (await complete_chat(messages, temperature=0)).strip()
                # Защита: нормализация обычно удлиняет текст; резкое укорачивание =
                # обрыв/отказ модели → откатываемся на rule-based для этого окна
                # и НЕ кэшируем (чтобы при следующем запуске получить полноценный).
                if not result or len(result) < 0.6 * len(window):
                    log.warning("LLM-нормализация подозрительно коротка — откат на rule-based.")
                    out_windows.append(fallback(window))
                    continue
                if language == "uk":
                    from collections import Counter
                    import unicodedata
                    original = unicodedata.normalize("NFC", window).casefold()
                    candidate = unicodedata.normalize("NFC", result).casefold()
                    stressed = re.findall(r"[а-яіїєґ’ʼ'\u0301-]+", original)
                    required = Counter(word for word in stressed if "\u0301" in word)
                    actual = Counter(re.findall(r"[а-яіїєґ’ʼ'\u0301-]+", candidate))
                    if (set(candidate) - set(original)) & set("ыэёъ") or any(actual[word] < count for word, count in required.items()):
                        out_windows.append(fallback(window))
                        continue
                tts_norm_cache.put(window, signature, result)
                out_windows.append(result)
            except Exception as e:  # noqa: BLE001
                log.warning("LLM-нормализация не удалась (%s) — откат на rule-based.", e)
                out_windows.append(fallback(window))
        return "\n\n".join(out_windows)

    return _normalize


def _cloud_engine_info(name: str) -> dict:
    """Каталог голосов и флаг готовности облачного движка (для /api/tts/voices)."""
    st = get_tts_engine(name).get_status()
    return {
        "speakers": st["speakers"],
        "fixed_rate": True,  # частоту диктует провайдер
        "cloud": True,
        "needs_config": st["status"] == "needs_config",
        "hifi": st.get("hifi", []),
    }


@app.get("/api/tts/ukrainian/dictionary")
def ukrainian_dictionary_get():
    from .config import _app_dir
    from .tts.stress_uk import load_dictionary
    try:
        return {"dictionary": load_dictionary(_app_dir() / "stress_uk.json")}
    except (ValueError, OSError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


class UkrainianAccentRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    stress: str = "dictionary"


@app.post("/api/tts/ukrainian/accent")
async def ukrainian_accent_preview(body: UkrainianAccentRequest):
    if body.stress not in ("dictionary", "model"):
        return JSONResponse({"error": "Invalid stress mode"}, status_code=400)
    try:
        engine = get_tts_engine("ukrainian_tts", device="cpu")
        accented = await asyncio.to_thread(engine.accentize, body.text, body.stress)
        return {"text": accented}
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.post("/api/tts/ukrainian/dictionary")
def ukrainian_dictionary_save(dictionary: dict):
    from .config import _app_dir
    from .tts.stress_uk import save_dictionary
    try:
        return {"dictionary": save_dictionary(_app_dir() / "stress_uk.json", dictionary)}
    except (ValueError, OSError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.get("/api/tts/voices")
async def tts_voices():
    ts = get_settings().tts
    return {
        "engine": ts.engine,
        "engines": {
            # fixed_rate=True → частоту диктует движок, UI прячет выбор.
            "silero": {"speakers": SPEAKERS_V4_RU, "fixed_rate": False},
            "piper": {"speakers": PIPER_VOICES, "fixed_rate": True},
            "ukrainian_tts": {"speakers": list(UKRAINIAN_SPEAKERS), "fixed_rate": True},
            "yandex": _cloud_engine_info("yandex"),
            "sber": _cloud_engine_info("sber"),
            "edge": _cloud_engine_info("edge"),
            "speechma": _cloud_engine_info("speechma"),
        },
        "speakers": SPEAKERS_V4_RU,  # совместимость со старым фронтендом
        "tts": protect(ts.model_dump()),
    }


@app.post("/api/tts/pptx-preview")
async def tts_pptx_preview(file: UploadFile = File(...)):
    filename = file.filename or ""
    if not filename.lower().endswith(".pptx"):
        return JSONResponse({"error": "Оберіть файл PowerPoint із розширенням .pptx."}, status_code=400)
    data = await file.read()
    if not data:
        return JSONResponse({"error": "Файл порожній."}, status_code=400)
    try:
        slides = decode_pptx(data)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    if not any(slide["text"].strip() or slide["notes"].strip() for slide in slides):
        return JSONResponse({"error": "У презентації немає тексту слайдів або нотаток для озвучення."}, status_code=400)
    return {"slides": slides}


@app.post("/api/tts/text-preview")
async def tts_text_preview(file: UploadFile = File(...), options: str = Form("{}")):
    if Path(file.filename or "").suffix.lower() not in (".txt", ".rtf", ".pptx"):
        return JSONResponse({"error": "Підтримуються лише файли .txt, .rtf і .pptx."}, status_code=400)
    try:
        opts = json.loads(options)
        if not isinstance(opts, dict):
            raise ValueError("Invalid preview options")
        text = decode_book(await file.read(), file.filename, opts.get("pptx_include_notes"), opts.get("pptx_notes"), opts.get("pptx_slide_texts"))
        if not text.strip():
            raise ValueError("У файлі немає тексту для озвучення.")
        return {"text": text}
    except (ValueError, TypeError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.post("/api/tts/synthesize")
async def tts_synthesize(file: UploadFile = File(...), options: str = Form("{}")):
    """Озвучення TXT/RTF/PPTX через поточний TTS-рушій."""
    data = await file.read()
    if not data:
        return JSONResponse({"error": "Файл пустой"}, status_code=400)

    try:
        opts = json.loads(options) if options else {}
        if not isinstance(opts, dict):
            opts = {}
    except Exception:  # noqa: BLE001
        opts = {}

    is_pptx = bool(file.filename and file.filename.lower().endswith(".pptx")) or opts.get("pptx_prepared_text") is True
    try:
        text = decode_book(data, file.filename, opts.get("pptx_include_notes"), opts.get("pptx_notes"), opts.get("pptx_slide_texts"))
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    if not text.strip():
        return JSONResponse({"error": "У файлі немає тексту для озвучення."}, status_code=400)

    ts = get_settings().tts
    title = (opts.get("title") or "").strip() or Path(file.filename or "Книга").stem or "Книга"
    author = (opts.get("author") or "").strip()
    engine = (opts.get("engine") or ts.engine or "silero").lower()
    if engine not in ("silero", "piper", "yandex", "sber", "edge", "speechma", "ukrainian_tts"):
        engine = "silero"
    if engine == "piper":
        speaker = opts.get("speaker") or ts.piper.speaker
        # Частоту для Piper выбирает сам голос — pipeline согласует её (resolve).
        sample_rate = int(opts.get("sample_rate") or ts.silero.sample_rate)
        synth_opts = {"length_scale": float(opts.get("length_scale") or ts.piper.length_scale)}
    elif engine == "ukrainian_tts":
        speaker = opts.get("speaker") or ts.ukrainian_tts.speaker
        sample_rate = 0
        synth_opts = {"stress": opts.get("stress") or ts.ukrainian_tts.stress,
                      "speed": float(opts.get("speed", ts.ukrainian_tts.speed))}
    elif engine in ("yandex", "sber", "edge", "speechma"):
        # Секреты движок берёт сам из settings (edge-tts — без секретов); в формуле
        # их НЕ передаём. Частоту диктует провайдер — pipeline согласует (resolve).
        if engine == "yandex":
            fallback_voice = ts.yandex.voice
        elif engine == "sber":
            fallback_voice = ts.sber.voice
        elif engine == "speechma":
            fallback_voice = ts.speechma.voice
        else:
            fallback_voice = ts.edge.voice
        speaker = opts.get("speaker") or fallback_voice
        sample_rate = 0
        synth_opts = {}
    else:
        speaker = opts.get("speaker") or ts.silero.speaker
        sample_rate = int(opts.get("sample_rate") or ts.silero.sample_rate)
        synth_opts = {"put_accent": ts.silero.put_accent, "put_yo": ts.silero.put_yo}
    audio_format = opts.get("format") or ts.export.format
    split_chapters = bool(opts.get("split_chapters", ts.export.split_chapters))
    bitrate = int(opts.get("bitrate") or ts.export.bitrate)
    use_llm = bool(opts.get("use_llm", ts.normalize.use_llm))
    accent = bool(opts.get("accent", ts.accent.enabled))
    per_sentence = bool(opts.get("pause_each_sentence", ts.pause_each_sentence))
    chapter_pattern = r"^# Слайд \d+$" if is_pptx else (ts.chapter_pattern or "").strip() or None

    # Запоминаем выбор со страницы «Озвучка» между сеансами (движок, голос,
    # частота, формат, разбивка, ударения, LLM). title/author — свойства книги, их
    # не сохраняем. Падение записи настроек не должно мешать синтезу.
    persist = {
        "engine": engine,
        "export": {"format": audio_format},
        "normalize": {"use_llm": use_llm},
        "accent": {"enabled": accent},
        "pause_each_sentence": per_sentence,
    }
    if not is_pptx:
        persist["export"]["split_chapters"] = split_chapters
    if engine == "piper":
        persist["piper"] = {"speaker": speaker, "length_scale": synth_opts["length_scale"]}
    elif engine == "ukrainian_tts":
        persist["ukrainian_tts"] = {"speaker": speaker, "stress": synth_opts["stress"], "speed": synth_opts["speed"]}
    elif engine == "yandex":
        persist["yandex"] = {"voice": speaker}
    elif engine == "sber":
        persist["sber"] = {"voice": speaker}
    elif engine == "edge":
        persist["edge"] = {"voice": speaker}
    elif engine == "speechma":
        persist["speechma"] = {"voice": speaker}
    else:
        persist["silero"] = {"speaker": speaker, "sample_rate": sample_rate}
    try:
        update_settings({"tts": persist})
    except Exception:  # noqa: BLE001
        log.warning("Не удалось сохранить настройки озвучки", exc_info=True)

    # Уникальная папка на запуск — повтор той же книги не затирает предыдущую озвучку.
    out_dir = _audiobooks_dir() / f"{tts_export.sanitize_filename(title)}_{uuid.uuid4().hex[:8]}"
    is_ukrainian_voice = (
        engine in ("ukrainian_tts", "speechma")
        or (engine == "piper" and speaker.startswith("uk_"))
        or (engine == "edge" and speaker.startswith("uk-UA-"))
    )
    normalizer = _build_tts_normalizer("uk" if is_ukrainian_voice else "ru") if use_llm else None

    async def event_source():
        try:
            async for ev in tts_pipeline.synthesize(
                text=text,
                out_dir=out_dir,
                title=title,
                author=author,
                speaker=speaker,
                sample_rate=sample_rate,
                audio_format=audio_format,
                bitrate=bitrate,
                split_chapters=split_chapters,
                engine_name=engine,
                synth_opts=synth_opts,
                accent=accent,
                accent_model_size=ts.accent.model_size,
                per_sentence=per_sentence,
                pauses=ts.pauses.model_dump(),
                chapter_pattern=chapter_pattern,
                normalizer=normalizer,
            ):
                if ev.get("done"):
                    try:
                        run = tts_runs.create_run(
                            title=title, author=author, engine=engine, voice=speaker,
                            output_dir=ev.get("output_dir") or str(out_dir),
                            files=ev.get("files") or [],
                        )
                        ev["run_id"] = run["id"]
                    except Exception:  # noqa: BLE001
                        log.warning("Не удалось записать озвучку в историю", exc_info=True)
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
        except Exception as exc:  # noqa: BLE001
            log.exception("Озвучивание не удалось")
            yield "data: " + json.dumps({"error": format_llm_user_error(exc)}, ensure_ascii=False) + "\n\n"

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


class TTSTestBody(BaseModel):
    engine: str = "silero"
    speaker: str = ""


@app.post("/api/tts/test")
async def tts_test(body: TTSTestBody):
    """Синтез короткой фразы — проверка настроек/ключей движка. Не бросает 5xx,
    чтобы UI мог прочитать JSON с ошибкой."""
    name = (body.engine or "").lower()
    if name not in ("silero", "piper", "yandex", "sber", "edge", "speechma", "ukrainian_tts"):
        return JSONResponse({"ok": False, "error": "Неизвестный движок"}, status_code=400)
    try:
        eng = get_tts_engine(name)
        await asyncio.to_thread(eng.initialize)
        ts = get_settings().tts
        if name == "yandex":
            speaker = body.speaker or ts.yandex.voice
        elif name == "sber":
            speaker = body.speaker or ts.sber.voice
        elif name == "edge":
            speaker = body.speaker or ts.edge.voice
        elif name == "speechma":
            speaker = body.speaker or ts.speechma.voice
        elif name == "ukrainian_tts":
            speaker = body.speaker or ts.ukrainian_tts.speaker
        elif name == "piper":
            speaker = body.speaker or ts.piper.speaker
        else:
            speaker = body.speaker or ts.silero.speaker
        sample_rate = eng.resolve_sample_rate(speaker, 0)
        sample_text = "Перевірка голосу українською мовою." if name in ("ukrainian_tts", "speechma") or speaker.startswith("uk-UA-") else "Проверка связи."
        audio = await asyncio.to_thread(eng.synth, sample_text, speaker, sample_rate)
        return {"ok": bool(len(audio)), "samples": int(len(audio))}
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"ok": False, "error": format_llm_user_error(e)}, status_code=200)


class TTSRevealBody(BaseModel):
    path: str


@app.post("/api/tts/reveal")
async def tts_reveal(body: TTSRevealBody):
    """Открывает папку с результатом в проводнике."""
    p = Path(body.path)
    if not p.exists():
        return JSONResponse({"error": "Папка не найдена"}, status_code=404)
    try:
        if sys.platform == "win32":
            os.startfile(str(p))  # noqa: S606
        elif sys.platform == "darwin":
            import subprocess
            subprocess.run(["open", str(p)], check=False)
        else:
            import subprocess
            subprocess.run(["xdg-open", str(p)], check=False)
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": str(e)}, status_code=500)
    return {"ok": True}


@app.get("/api/tts/audio")
async def tts_audio(path: str):
    """Отдаёт готовый аудиофайл для встроенного плеера. Только из папки audiobooks."""
    root = _audiobooks_dir().resolve()
    p = Path(path).resolve()
    if p != root and root not in p.parents:
        return JSONResponse({"error": "Доступ запрещён"}, status_code=403)
    if not p.is_file():
        return JSONResponse({"error": "Файл не найден"}, status_code=404)
    return FileResponse(str(p))


@app.get("/api/tts/runs")
async def tts_runs_list():
    """История озвучек (зеркало списка расшифровок)."""
    return {"runs": tts_runs.list_runs()}


@app.get("/api/tts/runs/{rid}")
async def tts_runs_get(rid: str):
    rec = tts_runs.get_run(rid)
    if not rec:
        return JSONResponse({"error": "Озвучка не найдена"}, status_code=404)
    return rec


@app.delete("/api/tts/runs/{rid}")
async def tts_runs_delete(rid: str):
    if not tts_runs.delete_run(rid):
        return JSONResponse({"error": "Озвучка не найдена"}, status_code=404)
    return {"ok": True}


def run_server(host: str = "127.0.0.1", port: Optional[int] = None):
    import uvicorn
    if port is None:
        port = get_settings().app.port
    uvicorn.run("backend.main:app", host=host, port=port, log_level="info")
