"""Project-local credentials in the ignored .env file; API replies use references."""
from __future__ import annotations

import json
import threading
import re
import uuid
from pathlib import Path

SECRET_FIELDS = {"api_key", "client_secret", "access_token", "refresh_token", "password"}
PREFIX = "local-secret:"
_lock = threading.RLock()


def store_path() -> Path:
    from .config import _app_dir
    return _app_dir() / ".env"


def _read() -> dict:
    path = store_path()
    if not path.exists():
        return {}
    secrets = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        match = re.match(r"^\s*(?:export\s+)?ZAPIS_SECRET_([A-Fa-f0-9]{32})\s*=\s*(.*?)\s*$", line)
        if not match:
            continue
        identifier, value = match.groups()
        if value.startswith('"'):
            try:
                value = json.loads(value)
            except ValueError:
                raise ValueError("Invalid quoted credential in local .env; check its format.") from None
        elif value.startswith("'") and value.endswith("'"):
            value = value[1:-1]
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0]
        if not isinstance(value, str):
            raise ValueError("Local .env credential must be a string.")
        secrets[identifier.lower()] = value
    return secrets


def _write(secrets: dict) -> None:
    path = store_path()
    existing = path.read_text(encoding="utf-8-sig") if path.exists() else "# Local Zapis credentials. Never commit this file.\n"
    # Preserve unrelated environment variables and comments.
    lines = [line for line in existing.splitlines() if not re.match(r"^\s*(?:export\s+)?ZAPIS_SECRET_[A-Fa-f0-9]{32}\s*=", line)]
    lines += ["ZAPIS_SECRET_" + ref.upper() + "=" + json.dumps(value, ensure_ascii=False) for ref, value in secrets.items()]
    temporary = path.with_name(".env.tmp")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    temporary.replace(path)


def protect(data):
    """Replace secrets with opaque references; persist values in the ignored .env first."""
    with _lock:
        secrets = _read()
        changed = False

        def visit(value):
            nonlocal changed
            if isinstance(value, list):
                return [visit(item) for item in value]
            if not isinstance(value, dict):
                return value
            out = {}
            for key, item in value.items():
                if key in SECRET_FIELDS and isinstance(item, str) and item:
                    if item.startswith(PREFIX):
                        if item[len(PREFIX):] not in secrets:
                            raise ValueError("Local credential reference is not available on this computer.")
                        out[key] = item
                        continue
                    identifier = next((ref for ref, secret in secrets.items() if secret == item), None)
                    if identifier is None:
                        identifier = uuid.uuid4().hex
                        secrets[identifier] = item
                        changed = True
                    out[key] = PREFIX + identifier
                else:
                    out[key] = visit(item)
            return out

        result = visit(data)
        if changed:
            _write(secrets)
        return result


def resolve(data):
    with _lock:
        secrets = _read()

        def visit(value):
            if isinstance(value, list):
                return [visit(item) for item in value]
            if not isinstance(value, dict):
                return value
            out = {}
            for key, item in value.items():
                if key in SECRET_FIELDS and isinstance(item, str) and item.startswith(PREFIX):
                    identifier = item[len(PREFIX):]
                    if identifier not in secrets:
                        raise ValueError("Local credential is missing. Enter the API key again in settings.")
                    out[key] = secrets[identifier]
                else:
                    out[key] = visit(item)
            return out

        return visit(data)
