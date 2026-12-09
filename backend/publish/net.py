"""HTTP for platform APIs: JSON calls and streamed (chunked) file uploads.

Stdlib only. Retries 429/5xx with backoff. Never loads a whole video into
memory: uploads read the file chunk by chunk.
"""
from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

from backend.logging import get_logger

log = get_logger("publish.net")


class PlatformError(RuntimeError):
    """A platform refused the request. ``code`` is the platform's error code."""

    def __init__(self, message: str, *, status: int = 0, code: str = "", body: str = ""):
        super().__init__(message)
        self.status = status
        self.code = code
        self.body = body


@dataclass
class Response:
    status: int
    headers: dict = field(default_factory=dict)
    body: bytes = b""

    def json(self):
        try:
            return json.loads(self.body.decode("utf-8") or "null")
        except ValueError:
            return None

    def header(self, name: str) -> str:
        for k, v in self.headers.items():
            if k.lower() == name.lower():
                return v
        return ""


def request(method: str, url: str, *, headers: dict | None = None, data=None,
            json_body=None, form: dict | None = None, timeout: float = 120.0,
            retries: int = 3, ok=(200, 201, 202, 204, 206, 308)) -> Response:
    hdrs = dict(headers or {})
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json; charset=UTF-8")
    elif form is not None:
        data = urllib.parse.urlencode(form).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")
    delay = 2.0
    for attempt in range(retries + 1):
        # ``data`` may be a callable that returns a fresh body (e.g. an open file or a
        # generator) for every attempt, so large uploads stream instead of sitting in memory.
        body = data() if callable(data) else data
        req = urllib.request.Request(url, data=body, method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return Response(resp.status, dict(resp.headers), resp.read())
        except urllib.error.HTTPError as exc:
            body = exc.read()
            if exc.code in ok:
                return Response(exc.code, dict(exc.headers or {}), body)
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(delay)
                delay = min(delay * 2, 30)
                continue
            text = body.decode("utf-8", "replace")[:1000]
            raise PlatformError(f"HTTP {exc.code}: {text}", status=exc.code,
                                code=_error_code(text), body=text) from exc
        except (urllib.error.URLError, OSError, http.client.HTTPException) as exc:
            # URLError, timeouts, dropped connections (WinError 10054), IncompleteRead...
            if attempt < retries:
                time.sleep(delay)
                delay = min(delay * 2, 30)
                continue
            reason = getattr(exc, "reason", None) or exc.__class__.__name__
            raise PlatformError(f"Network error: {reason} {exc}".strip()) from exc
    raise PlatformError("unreachable")


def _error_code(text: str) -> str:
    try:
        data = json.loads(text)
    except ValueError:
        return ""
    err = data.get("error") if isinstance(data, dict) else None
    if isinstance(err, dict):
        return str(err.get("code") or err.get("status") or err.get("type") or "")
    if isinstance(err, str):
        return err
    return ""


def file_body(path: str, start: int = 0, length: int | None = None):
    """A callable giving a streaming body for part (or all) of a file."""
    def make():
        def gen():
            remaining = length
            with open(path, "rb") as f:
                f.seek(start)
                while remaining is None or remaining > 0:
                    piece = f.read(1024 * 1024 if remaining is None else min(1024 * 1024, remaining))
                    if not piece:
                        break
                    if remaining is not None:
                        remaining -= len(piece)
                    yield piece
        return gen()
    return make


def multipart_body(fields: dict, file_field: str, path: str, content_type: str):
    """(callable body, content_type, length) for a streamed multipart upload."""
    import os
    boundary = "----visionai" + os.urandom(8).hex()
    head = b"".join(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                    for k, v in fields.items())
    head += (f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; '
             f'filename="{os.path.basename(path)}"\r\nContent-Type: {content_type}\r\n\r\n').encode()
    tail = f"\r\n--{boundary}--\r\n".encode()
    length = len(head) + os.path.getsize(path) + len(tail)

    def make():
        def gen():
            yield head
            yield from file_body(path)()
            yield tail
        return gen()
    return make, f"multipart/form-data; boundary={boundary}", length


def read_chunks(path: str, chunk_size: int):
    """Yield (offset, bytes) pieces of a file."""
    with open(path, "rb") as f:
        offset = 0
        while True:
            piece = f.read(chunk_size)
            if not piece:
                break
            yield offset, piece
            offset += len(piece)
