"""Tiny HTTP helper for cloud AI APIs (stdlib only, no extra dependency).

Retries on rate limits (429) and server errors with backoff, honouring
``Retry-After``. Free tiers hit 429 often; a daily quota that stays
exhausted surfaces as ``QuotaExceeded`` so analysis can resume later.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
import uuid

from backend.logging import get_logger

log = get_logger("http")


class QuotaExceeded(RuntimeError):
    """The free-tier quota is used up for now (still 429 after retries)."""


class APIError(RuntimeError):
    pass


def _request(req: urllib.request.Request, timeout: float, retries: int) -> bytes:
    delay = 2.0
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")[:500]
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries:
                wait = delay
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                if retry_after and retry_after.isdigit():
                    wait = min(float(retry_after), 60.0)
                log.warning("API busy, retrying", extra={
                    "status": exc.code, "wait": wait, "attempt": attempt + 1})
                time.sleep(wait)
                delay = min(delay * 2, 60.0)
                continue
            if exc.code == 429:
                raise QuotaExceeded(f"Free-tier limit reached: {body}") from exc
            raise APIError(f"HTTP {exc.code}: {body}") from exc
        except urllib.error.URLError as exc:
            if attempt < retries:
                time.sleep(delay)
                delay = min(delay * 2, 60.0)
                continue
            raise APIError(f"Network error: {exc.reason}") from exc
    raise APIError("unreachable")


def post_json(url: str, payload: dict, headers: dict[str, str] | None = None,
              *, timeout: float = 120.0, retries: int = 4) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST", headers={
        "Content-Type": "application/json", **(headers or {})})
    return json.loads(_request(req, timeout, retries).decode("utf-8"))


def post_multipart(url: str, fields: dict, file_field: str, filename: str,
                   file_bytes: bytes, content_type: str,
                   headers: dict[str, str] | None = None,
                   *, timeout: float = 300.0, retries: int = 4) -> dict:
    boundary = uuid.uuid4().hex
    parts: list[bytes] = []
    for name, value in fields.items():
        # A list value repeats the field (e.g. "timestamp_granularities[]").
        for v in (value if isinstance(value, (list, tuple)) else [value]):
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
                         f"{v}\r\n".encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; '
                 f'filename="{filename}"\r\nContent-Type: {content_type}\r\n\r\n'.encode())
    parts.append(file_bytes)
    parts.append(f"\r\n--{boundary}--\r\n".encode())
    req = urllib.request.Request(url, data=b"".join(parts), method="POST", headers={
        "Content-Type": f"multipart/form-data; boundary={boundary}", **(headers or {})})
    return json.loads(_request(req, timeout, retries).decode("utf-8"))
