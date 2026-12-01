"""Per-user credentials outside the checkout, encrypted with Windows DPAPI."""
from __future__ import annotations

import ctypes
import json
import os
import threading
import uuid
from pathlib import Path

SECRET_FIELDS = {"api_key", "client_secret", "access_token", "refresh_token", "password"}
PREFIX = "local-secret:"
_lock = threading.RLock()


def store_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share")) / "Zapis"
    return base / "credentials.dpapi"


def _crypt(data: bytes, decrypt: bool = False) -> bytes:
    if os.name != "nt":
        raise RuntimeError("Local credential encryption requires Windows DPAPI.")
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]

    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    source = Blob(len(data), buffer)
    output = Blob()
    dll = ctypes.WinDLL("crypt32", use_last_error=True)
    fn = dll.CryptUnprotectData if decrypt else dll.CryptProtectData
    fn.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    fn.restype = wintypes.BOOL
    if not fn(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(output)):
        raise RuntimeError("Windows could not unlock the local credential store.")
    try:
        return ctypes.string_at(output.data, output.size)
    finally:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.LocalFree.argtypes = [ctypes.c_void_p]
        kernel.LocalFree(ctypes.cast(output.data, ctypes.c_void_p))


def _read() -> dict:
    path = store_path()
    if not path.exists():
        return {}
    return json.loads(_crypt(path.read_bytes(), decrypt=True).decode("utf-8"))


def protect(data):
    """Replace secrets with opaque references; persist encrypted values first."""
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
            path = store_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            encrypted = _crypt(json.dumps(secrets, ensure_ascii=False).encode("utf-8"))
            temporary = path.with_suffix(".tmp")
            temporary.write_bytes(encrypted)
            temporary.replace(path)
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
