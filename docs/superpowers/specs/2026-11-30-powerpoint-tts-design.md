# PowerPoint narration design

## Intent

Let the audiobook workflow accept `.pptx` files and produce one audio file using the selected TTS engine and voice.

## Requirements

- Read slides in presentation order.
- Always include readable text from each slide.
- Include speaker notes after that slide's text when selected. The preview starts with notes enabled; users can disable notes that are purely technical.
- If a slide has no speaker notes, its slide text is still narrated.
- Keep slide boundaries as paragraph breaks and use the existing audiobook export, output format, and synthesis settings.
- Do not send presentation contents to an external service for classification.
- Malformed or text-free PowerPoint files produce a clear input error.

## Approaches

- Add a `.pptx` extension to the existing text decoder and read slide text only. This is small but discards presenter narration.
- Extract both slide text and notes, show a per-slide preview with note checkboxes, and synthesize the selected content in order (selected). The checkbox lets the user exclude production notes without an unreliable semantic guess.

## Design calls

- Parse the OOXML ZIP with Python's standard `zipfile` and `xml.etree.ElementTree`; avoid a new runtime dependency.
- Reuse the current `/api/tts/synthesize` route and TTS pipeline. Add a local preview route to expose slide text and notes before synthesis.
- Create one output file for a presentation regardless of the regular audiobook chapter-splitting preference; do not overwrite that saved preference.
- For each slide, concatenate slide text first and selected notes second. Blank slides with notes still speak their notes.
- Default to including all non-empty notes and let the user uncheck technical notes per slide.
