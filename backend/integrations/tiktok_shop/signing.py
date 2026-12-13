"""Request signing for the TikTok Shop Partner API (HMAC-SHA256).

Algorithm (verify against the official docs before enabling real traffic):

    base_string = app_secret + path
                + concat(sorted(k + v for params except sign/access_token))
                + body + app_secret
    sign        = hex(HMAC-SHA256(app_secret, base_string))

The exclusion list and parameter ordering live in this single function so a
documented correction is a one-line change.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

# Parameters that are never part of the signed string.
UNSIGNED_PARAMS = frozenset({"sign", "access_token"})


def sign_request(
    *,
    app_secret: str,
    path: str,
    params: dict[str, str] | None = None,
    body: str | None = None,
) -> str:
    signed = {k: v for k, v in (params or {}).items() if k not in UNSIGNED_PARAMS}
    base = app_secret + path
    for key in sorted(signed):
        base += f"{key}{signed[key]}"
    base += body or ""
    base += app_secret
    return hmac.new(app_secret.encode(), base.encode("utf-8"), hashlib.sha256).hexdigest()


def build_signed_query(
    *,
    app_key: str,
    app_secret: str,
    path: str,
    access_token: str | None = None,
    params: dict[str, str] | None = None,
    body: str | None = None,
) -> dict[str, str]:
    """Return query params including app_key, timestamp, access_token and sign."""
    query: dict[str, str] = dict(params or {})
    query["app_key"] = app_key
    query.setdefault("timestamp", str(int(time.time())))
    if access_token:
        query["access_token"] = access_token
    query["sign"] = sign_request(app_secret=app_secret, path=path, params=query, body=body)
    return query


def encode_body(payload: object | None) -> str | None:
    if payload is None:
        return None
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False, sort_keys=True)


def build_url(base_url: str, path: str, query: dict[str, str]) -> str:
    return f"{base_url.rstrip('/')}{path}?{urlencode(sorted(query.items()))}"
