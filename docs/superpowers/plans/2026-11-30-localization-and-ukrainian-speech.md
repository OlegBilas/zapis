# Ukrainian speech tools and RU/UK interface

User authorized execution of accent preview, dictionary suggestions, Ukrainian Piper and full RU/UK UI switching.

- [x] Add all seven Ukrainian Piper choices (Lada x_low; Tetiana/Mykyta/Oleksa high; Lada/Mykyta/Tetiana medium) to the backend catalogue and normalize Ukrainian numbers without Russian rules.
- [x] Add local accent preview endpoint using the isolated Ukrainian environment.
- [x] Add contextual dictionary suggestions that require user confirmation.
- [x] Preserve actual accented synthesis text beside audio.
- [x] Translate static/dynamic UI and add persistent RU/UK switch without modifying user documents.
- [x] Add editable accent preview to audiobook workflow and attribution links.
- [x] Check syntax, relevant existing checks and frontend localization behavior.

Compatibility: keep installed ukrainian-word-stress 1.1.0; do not upgrade its dependencies as part of this feature. Preserve explicit acute accents and user dictionary priority. Model/dataset training and Kaldi alignment are future work.


Validation completed so far: JS/Python syntax checks, existing core TTS script 15/15, catalogue/explicit-accent precedence/unit normalization smoke checks, mock medium voice routing (speaker IDs 0/1/2 and shared accented input), and worker JSON protocol/acute conversion with stub upstream. Live accent worker timed out after 180 seconds; upstream package initializer calls stanza.download('uk') and required NLP resources are not confirmed present in this restricted environment. No real Piper model downloads or listening acceptance performed.


Final checks: zero uncovered explicitly localized static/dynamic keys; unique HTML IDs; no value translations on input/textarea/select; VM checks of reversible RU/UK selection, persistence and dynamic statuses preserving filenames; syntax and diff checks. Fixed translated video upload labels so language changes update a caption span rather than removing the file input. Browser visual QA unavailable. Live accent preparation remains unverified due a 180-second timeout; Piper model listening acceptance not performed.
