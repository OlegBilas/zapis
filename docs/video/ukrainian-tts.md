# Ukrainian TTS (experimental)

Install Python 3.10 and Git on Windows, then run PREPARE-UKRAINIAN-TTS.cmd.
The isolated environment is separate from PREPARE-VIDEO.cmd.
First synthesis downloads model assets. CPU is the default.
Use the Ukrainian TTS engine in the narration or video tab.

CLI:
    zapis.cmd video voices --engine ukrainian_tts
    zapis.cmd video preview --engine ukrainian_tts --speaker oleksa --text "Перевірка озвучення."
    zapis.cmd video render campaign.json --engine ukrainian_tts --speaker oleksa --stress dictionary

Create stress_uk.json in the application root, for example:
    {"слово": "сло́во"}

Use a combining acute accent (U+0301) after the stressed vowel.
Explicit accents in narration take precedence over dictionary entries.
The dictionary is read on synthesis. Keep the source text separately if subtitles must not show accents.
The model and installation require real Windows smoke testing before release.

## Tempo and dictionary editor

Install FFmpeg on PATH for speeds other than 1.0. Use --speed 0.7 through 1.5 for preview or render. The UI offers a speed slider and a dictionary dialog with vowel selection, search, editing, deletion, audio preview and JSON import/export. Import merges entries. Changes are saved immediately. The editor handles individual word forms, not phrase-level dictionary entries.
