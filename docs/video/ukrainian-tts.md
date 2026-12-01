# Ukrainian TTS (experimental)

Install Python 3.11 and Git on Windows, then run PREPARE-UKRAINIAN-TTS.cmd.
The isolated environment is separate from PREPARE-VIDEO.cmd.
First synthesis downloads model assets. CPU is the default.
Use the Ukrainian TTS engine in the narration or video tab.
In default TTS settings, choose its Ukrainian voice, speed, and stress mode; unrelated Piper and Silero controls are hidden while this engine is selected.

CLI:
    zapis.cmd video voices --engine ukrainian_tts
    zapis.cmd video preview --engine ukrainian_tts --speaker oleksa --text "Перевірка озвучення."
    zapis.cmd video render campaign.json --engine ukrainian_tts --speaker oleksa --stress dictionary

Create stress_uk.json in the application root, for example:
    {"слово": "сло́во"}

Use a combining acute accent (U+0301) after the stressed vowel.
Explicit accents in narration take precedence over dictionary entries.
The dictionary is read on synthesis. In the Ukrainian voice settings, open **Відкрити словник наголосів**. Enter the exact word form without an accent, click the vowel that carries the stress, check the preview, then choose **3. Зберегти слово**. For example, enter `молоко`, click the final `о`, and save `молоко́`. Each form used in your text needs its own entry. Keep the source text separately if subtitles must not show accents.
The model and installation require real Windows smoke testing before release.

## Tempo and dictionary editor

Speech speeds other than 1.0 use the atempo filter bundled in PyAV; no external ffmpeg.exe is needed. Use --speed 0.7 through 1.5 for preview or render. The UI offers a speed slider and a dictionary dialog with vowel selection, search, editing, deletion, audio preview and JSON import/export. Import merges entries. Changes are saved immediately. The editor handles individual word forms, not phrase-level dictionary entries.


## Accent tools and Ukrainian Piper

The audiobook screen offers an editable automatic accent preview. Prepare the text, review the suggested accents in context, and explicitly use the edited text for narration. Explicit combining acute accents have priority over the local dictionary. Dictionary suggestions accept an optional sentence; they are proposals and are only saved by the user.

The installed upstream dictionary/model libraries are reused in the isolated Python environment. First use may require their Stanza resources; preparation times out after 180 seconds with an actionable error. The current dependency version is retained rather than upgrading to an incompatible API.

Ukrainian TTS audiobook runs also save the actual spoken accented text as `accented-text.txt` in the output directory. This file follows the normalized text used by the engine.

Piper includes `uk_UA-lada-x_low` (Ukrainian Lada, 16 kHz), downloaded on first use. It uses Piper phonemization; the Ukrainian TTS accent editor does not claim to control Piper phonemes.

## Attribution

- Ukrainian TTS model training: [Yurii Paniv](https://github.com/robinhad/ukrainian-tts).
- Open Ukrainian speech datasets: [Yehor Smoliakov and contributors](https://github.com/egorsmkv/ukrainian-tts-datasets).
- Dmytro voice: [Dmytro Chaplynskyi](https://github.com/dchaplinsky).
- Training-data alignment and silence trimming: [Volodymyr Kyrylov, proger/uk](https://github.com/proger/uk).
- Dictionary stress: [Oleksiy Syvokon, ukrainian-word-stress](https://github.com/lang-uk/ukrainian-word-stress).
- Model stress: [Bohdan Mykhailenko and Yehor Smoliakov, ukrainian-accentor](https://github.com/egorsmkv/ukrainian-accentor).
- Piper Lada: [model card](https://huggingface.co/rhasspy/piper-voices/blob/main/uk/uk_UA/lada/x_low/MODEL_CARD), identifying its source dataset and Apache 2.0 dataset license.

The credits identify upstream work; Kaldi and training datasets are not added to Zapis runtime dependencies.


Additional Piper choices: `uk_UA-tetiana-high`, `uk_UA-mykyta-high`, `uk_UA-oleksa-high`, and `uk_UA-ukrainian_tts-medium#lada`, `#mykyta`, `#tetiana`. The medium model is shared in the cache and uses speaker IDs 0, 1, 2. It consumes accented Ukrainian characters, so Zapis prepares accents with the isolated Ukrainian environment before invoking Piper. The other Ukrainian Piper models use espeak.


## Editing notes and accents

PPTX preview cards contain editable speaker-note fields. Remove technical source paths or rewrite the explanation there. The edited notes are sent with the presentation for text preparation and synthesis; unselected notes remain excluded and the source PPTX file is unchanged.

Select one Ukrainian vowel or place the caret immediately after it, then click the stress button. Ctrl+Alt+A places/moves the stress in that word; Ctrl+Alt+R removes its stress. The same controls are available for slide notes and the final editable accent preview. Use the final preview explicitly before synthesizing; existing audio is not rewritten when text changes.

Ukrainian audiobook chunks receive a 5 ms edge fade before pauses are appended. This prevents boundary discontinuities, does not trim silence or change duration, and is not a claim that intrinsic voice-model buzzing is corrected. The inspected 24-minute Dmytro MP3 was 22050 Hz, with decoded peak 0.6804 and no full-scale samples; its stored speech speed was 1.0.


## Presentation files and normalization

The audiobook split checkbox becomes “Файл на слайд” for PPTX. Unchecked produces one file; checked exports each non-empty slide separately, keeping its slide text and selected edited notes together. Source slide markers are section metadata and are not spoken. The regular book-splitting preference is preserved.

The manual accent editor accepts TXT, RTF and PPTX via the same text-preview endpoint. Loading a file puts its readable text into the editable field immediately, so automatic accent generation is optional. The visible buttons above the field insert or remove one word's acute accent.

LLM normalization is available for Ukrainian TTS and Ukrainian Piper. It asks for Ukrainian output, protects explicit acute-accent tokens and falls back to local Ukrainian normalization for failed or invalid replies. This is separate from the engine's dictionary/model stress step. In dictionary mode upstream Ukrainian TTS uses ukrainian-word-stress with ukrainian-accentor fallback; model mode uses the accent model. Piper high/x_low use espeak, while the text-input medium voices use the dictionary preparation worker.


## Stress checkbox

In audiobook, video and default settings, **Наголоси для UKRAINIAN-TTS** replaces the stress-mode dropdown: checked selects `dictionary`, unchecked selects `model`. The dictionary editor remains available. Automatic accent preview and dictionary audio preview use the selected mode too. Silero retains its own ruaccent checkbox.


Preview tempo validation: 0.7, 1.0, 1.1 and 1.5 were checked with a 400 Hz tone; pitch remained approximately 400 Hz while duration changed inversely with speed. The supplied 15.581 s WAV became 14.175 s at speed 1.1. Preview requests have a five-minute client timeout; the server may still finish an in-flight synthesis after a disconnected request. Frontend asset URLs carry file versions so a page refresh retrieves current controls.


Slide text in PPTX preview is editable, with the same visible stress buttons as the notes. Both edited slide text and edited notes are sent to text preparation and synthesis; explicit empty slide-text edits are honored. The original PowerPoint file is never overwritten by these audio-only edits.


## Punctuation pauses

Ukrainian TTS and Piper synthesize punctuation-delimited phrases and ensure minimum internal gaps: comma 160 ms, colon/semicolon/dash 240 ms, sentence end 350 ms. Decimal numbers, times, initials, abbreviations and word-internal hyphens remain intact. Existing model silence counts toward the minimum. Ukrainian TTS prepares accents in full context before phrase synthesis; tempo adjustment runs on speech phrases before pauses are inserted, so speeds other than 1 do not shorten the configured gaps. Sentence boundaries between audiobook chunks and video chunks also honor the minimum; longer user-configured sentence pauses remain in force.

Scene-audio cache version was increased so old speech without enforced pauses is not reused. New behavior applies to newly generated audio, not already saved files.

Validation: `python tests/test_punctuation_pauses.py` covers parser exceptions, measured silence, existing silence, invalid samples and full-context preparation with a mocked Ukrainian voice. Real Piper Tetiana high output was generated and its inter-phrase silence measured as 160/240/160/240/350 ms. Comparison WAVs and measurement JSON are in `work/audio-analysis/punctuation-*`.
