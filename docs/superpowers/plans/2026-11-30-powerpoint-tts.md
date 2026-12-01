# PowerPoint TTS Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn `.pptx` slide text and selected speaker notes into one audiobook file using the existing TTS workflow.

**Architecture:** Add a standard-library OOXML reader that returns ordered slide text and notes, expose it through a local preview endpoint, and pass user-selected note slide numbers to the existing synthesis endpoint.

**Tech Stack:** Python `zipfile` and `xml.etree.ElementTree`, FastAPI, vanilla JavaScript.

**Spec:** `docs/superpowers/specs/2026-11-30-powerpoint-tts-design.md`

## Global Constraints

- Preserve slide order from `ppt/presentation.xml` relationships.
- Always narrate slide text; append notes only for selected slides.
- Use one output file per presentation and leave the saved non-PPTX chapter preference unchanged.
- Do not use an external service to classify presentation text.
- Do not add or run tests for this task.

## Review Focus

- Reordered slide relationships must preserve the presentation's actual order.
- Missing notes must not suppress slide text.
- Technical notes must be unselected by the user before synthesis, without removing slide text.
- A malformed PPTX or presentation with no readable text must return an actionable error.
- PPTX synthesis must remain one file without changing the user's saved split-chapter preference.

---

### Task 1: Extract ordered slide text and notes

**Files:**
- Modify: `backend/tts/reader.py`
- Modify: `backend/main.py`

**Interfaces:** Add `decode_pptx(data: bytes) -> list[dict]` returning `{number, text, notes}` entries; keep `decode_book` compatible with TXT and RTF.

- [x] Parse presentation relationships for slide order and notes relationships for each slide.
- [x] Extract paragraph text from slide XML and body-placeholder text from notes XML.
- [x] Add `POST /api/tts/pptx-preview`; return ordered slide data or a clear 400 error.
- [x] For `.pptx`, combine slide text with notes selected by slide number before the existing synthesis pipeline.

### Task 2: Add PPTX preview and synthesis controls

**Files:**
- Modify: `frontend/index.html`
- Modify: `frontend/static/tts.js`
- Modify: `frontend/static/style.css`

**Interfaces:** Preview endpoint returns `{slides: [{number, text, notes}]}`; synthesis options add `pptx_include_notes: number[]`.

- [x] Accept `.pptx` in the audiobook upload area and request the local preview.
- [x] Show slide text and per-slide note checkboxes, enabled by default for non-empty notes.
- [x] Keep slide text selected and submit the chosen note slide numbers.
- [x] For PPTX, force one output file while preserving the saved chapter preference for later TXT/RTF books.
