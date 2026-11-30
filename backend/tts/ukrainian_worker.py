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
            if request["op"] == "init":
                from ukrainian_tts.tts import TTS
                model = TTS(cache_folder=request["cache"], device=request["device"])
                result = {"rate": int(model.synthesizer.fs)}
            elif request["op"] == "synth":
                with open(request["output"], "w+b") as output:
                    model.tts(request["text"], request["speaker"], request["stress"], output)
                result = {}
            else:
                raise ValueError("Unknown operation")
        response = {"ok": True, **result}
    except Exception as exc:
        traceback.print_exc(file=sys.stderr)
        response = {"ok": False, "error": str(exc)}
    print(json.dumps(response, ensure_ascii=True), flush=True)
