# Ukrainian TTS Usability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Clarify Ukrainian stress dictionary editing and resolve the cached ESPnet stats file when Ukrainian synthesis starts.

**Architecture:** Keep the current dictionary dialog and HTTP contract, improve its client-side guidance and accessible state, and launch the isolated TTS worker from its model cache directory.

**Tech Stack:** Vanilla JavaScript, CSS, Python subprocess, existing FastAPI application.

**Spec:** `docs/superpowers/specs/2026-11-30-ukrainian-tts-usability-design.md`

## Global Constraints

- Dictionary keys are exact Ukrainian word forms; values contain one combining acute accent after a vowel.
- Keep cache files in `cache/ukrainian_tts` and do not change model dependencies.
- Keep unrelated application UI and user settings untouched.
- Do not add or run tests for this task.

## Review Focus

- Typing a different word must clear stale stress selection and preview state.
- Editing an existing entry must restore its selected vowel in the UI.
- Vowel controls must expose selection accessibly and visually.
- Empty dictionary state must explain how to add the first entry.
- Default voice, speed, and stress controls must match the selected engine and persist into that engine's settings section.
- The worker's working directory must be the same cache directory passed to `ukrainian_tts.TTS`.

---

### Task 1: Guide dictionary entry and review

**Files:**
- Modify: `frontend/static/ukrainian-dictionary.js`
- Modify: `frontend/static/style.css`
- Modify: `frontend/index.html`, `frontend/static/tts.js`, `frontend/static/video.js`, and `frontend/static/settings.js`
- Modify: `docs/video/ukrainian-tts.md`

**Interfaces:** Keep `/api/tts/ukrainian/dictionary` request and response unchanged.

- [x] Add Ukrainian step labels, exact-form help, and an empty state to the dialog.
- [x] Place its launch buttons outside the stress-mode labels and show them only for Ukrainian TTS.
- [x] Show engine-specific defaults in settings and persist Ukrainian voice, speed, and stress mode.
- [x] Keep vowel button `aria-pressed` state synchronized with selection; restore that state for edited entries.
- [x] Show the generated accented form before save and clear it when the source word changes.
- [x] Add namespaced styles for selected vowel and preview, then document the same workflow.

### Task 2: Resolve cached ESPnet stats path

**Files:**
- Modify: `backend/tts/engine_ukrainian.py`

**Interfaces:** Keep worker JSON-lines protocol unchanged.

- [x] Set `subprocess.Popen(..., cwd=str(cache))` so ESPnet resolves relative `feats_stats.npz` from the existing model cache.
- [x] Confirm the final diff changes only the worker launch context for this path fix.
