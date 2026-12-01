"""Persistent JSON-lines worker; stdout is reserved for protocol messages."""
import contextlib
import json
import sys
import traceback

model = None
for line in sys.stdin:
    try:
        request = json.loads(line)
        with contextlib.redirect_stdout(sys.stderr):
            if request["op"] in ("accent", "prepare"):
                from ukrainian_tts.stress import sentence_to_stress, stress_dict, stress_with_model
                from ukrainian_tts.formatter import preprocess_text
                mode = request.get("stress", "dictionary")
                if mode not in ("dictionary", "model"):
                    raise ValueError("Invalid stress mode")
                text = sentence_to_stress(preprocess_text(request["text"]),
                                          stress_with_model if mode == "model" else stress_dict)
                # Upstream uses a plus BEFORE the accented vowel.
                import re
                result = {"text": text if request["op"] == "prepare" else re.sub(r"\+([аеєиіїоуюяАЕЄИІЇОУЮЯ])", lambda m: m[1] + "\u0301", text)}
            elif request["op"] == "init":
                from ukrainian_tts.tts import TTS
                model = TTS(cache_folder=request["cache"], device=request["device"])
                result = {"rate": int(model.synthesizer.fs)}
            elif request["op"] == "synth":
                with open(request["output"], "w+b") as output:
                    _, accented_text = model.tts(request["text"], request["speaker"], request["stress"], output)
                result = {"text": accented_text}
            else:
                raise ValueError("Unknown operation")
        response = {"ok": True, **result}
    except Exception as exc:
        traceback.print_exc(file=sys.stderr)
        response = {"ok": False, "error": str(exc)}
    print(json.dumps(response, ensure_ascii=True), flush=True)
