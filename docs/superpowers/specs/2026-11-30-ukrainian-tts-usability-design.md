# Ukrainian TTS usability design

## Intent

Make adding a Ukrainian pronunciation override understandable from the UI, and make first synthesis find all model files in its cache. The dictionary stores exact word forms, with the combining acute accent after the stressed vowel.

## Goals and constraints

- Guide the user through entering a word, selecting a vowel, reviewing the accented form, and saving it.
- Make the selected vowel visible and accessible; explain that entries apply to the exact word form.
- Keep dictionary controls in Ukrainian without translating unrelated Russian UI.
- Place the dictionary launch button outside the stress-mode `<label>` and show it only for the Ukrainian engine.
- In default TTS settings, show controls that belong to the selected engine: Ukrainian voice, speed and stress mode for Ukrainian TTS; hide Piper, Silero, ruaccent, and LLM-normalization controls when they do not apply.
- Save the Ukrainian defaults under `tts.ukrainian_tts` and keep other engines' stored defaults intact.
- Keep Ukrainian TTS model files in `cache/ukrainian_tts`; do not copy large model assets into the application root.
- Preserve existing user settings and dictionary contents.

## Approaches

- Minimal: add one explanatory sentence to the existing dialog. This is the smallest change but leaves the key action easy to miss.
- Guided editor (selected): present the operation as short steps, show the generated stressed word, visibly mark the selected vowel, and provide a clear save action.

## Design and implementation calls

- Reuse the existing dialog and dictionary API. Add Ukrainian step labels, an empty-state message, an exact-form hint, a live stressed-word preview, and accessible pressed state for vowel buttons.
- When editing an entry, restore its selected vowel in the editor. Saving remains immediate and continues to use the existing JSON API.
- The ESPnet configuration names `feats_stats.npz` relatively. Launch the dedicated model worker with `cache/ukrainian_tts` as its working directory so that the existing cached file resolves without duplication.
- Update the Ukrainian TTS guide with the same entry workflow.

## Non-goals

- Translate the rest of the application.
- Change dictionary matching, accent precedence, synthesis behavior, or model dependencies.
- Re-download or relocate cached model files.
