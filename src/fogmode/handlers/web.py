"""Serves the web app (web/) from Lambda, behind the same API Gateway as /api, with the security headers.

Used when CloudFront is not available (new AWS accounts must be verified before they can create
distributions). The files are bundled into the Lambda package and read once per cold start.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import os
from pathlib import Path
from typing import Any

# The same headers the local dev server sends (devserver.py imports these), plus HSTS on HTTPS.
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "font-src 'self'; connect-src 'self'; manifest-src 'self'; worker-src 'self'; object-src 'none'; "
        "base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), clipboard-read=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}
HSTS = "max-age=31536000; includeSubDomains"

TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
         ".woff2": "font/woff2", ".webmanifest": "application/manifest+json", ".json": "application/json"}
COMPRESSIBLE = (".html", ".js", ".css", ".svg", ".webmanifest", ".json")

_files: dict[str, tuple[bytes, bytes | None, str, str]] | None = None  # path -> (raw, gzipped, type, etag)


def web_dir() -> Path:
    # In Lambda the package root holds fogmode/ and web/ side by side.
    return Path(os.environ.get("FOGMODE_WEB_DIR") or Path(__file__).resolve().parents[2] / "web")


def _load() -> dict[str, tuple[bytes, bytes | None, str, str]]:
    global _files
    if _files is None:
        files = {}
        root = web_dir()
        for path in root.rglob("*"):
            if path.is_file() and path.suffix in TYPES:
                raw = path.read_bytes()
                zipped = gzip.compress(raw, 6, mtime=0) if path.suffix in COMPRESSIBLE else None
                etag = '"' + hashlib.sha256(raw).hexdigest()[:16] + '"'
                files["/" + path.relative_to(root).as_posix()] = (raw, zipped, TYPES[path.suffix], etag)
        _files = files
    return _files


def _headers(extra: dict[str, str]) -> dict[str, str]:
    return {**SECURITY_HEADERS, "Strict-Transport-Security": HSTS, **extra}


def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    method = (event.get("httpMethod") or "GET").upper()
    path = event.get("path") or "/"
    if path.endswith("/"):
        path += "index.html"
    headers = {str(k).lower(): str(v) for k, v in (event.get("headers") or {}).items()}

    found = _load().get(path) if method in ("GET", "HEAD") else None
    if not found:  # only files that exist in web/ are ever served: no path tricks possible
        status = 404 if method in ("GET", "HEAD") else 405
        return {"statusCode": status, "headers": _headers({"Content-Type": "text/plain; charset=utf-8",
                                                           "Cache-Control": "no-store"}),
                "body": "Not found" if status == 404 else "Method not allowed", "isBase64Encoded": False}

    raw, zipped, ctype, etag = found
    # Fonts and icons never change; everything else is checked on each visit (cheap, thanks to the ETag).
    cache = "public, max-age=604800" if path.endswith((".woff2", ".png")) else "no-cache"
    base = {"Content-Type": ctype, "Cache-Control": cache, "ETag": etag, "Vary": "Accept-Encoding"}
    if headers.get("if-none-match") == etag:
        return {"statusCode": 304, "headers": _headers(base), "body": "", "isBase64Encoded": False}
    body = raw
    if zipped is not None and "gzip" in headers.get("accept-encoding", ""):
        body, base["Content-Encoding"] = zipped, "gzip"
    return {"statusCode": 200, "headers": _headers(base),
            "body": "" if method == "HEAD" else base64.b64encode(body).decode("ascii"), "isBase64Encoded": True}
