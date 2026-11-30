"""Community Notes requests using Actions secrets or the local xurl login."""

import json
import os
from typing import Any

import requests
from requests_oauthlib import OAuth1

from cnapi.xurl_util import run_xurl

OAUTH_NAMES = (
    "X_API_KEY",
    "X_API_KEY_SECRET",
    "X_ACCESS_TOKEN",
    "X_ACCESS_TOKEN_SECRET",
)
ERROR_REASONS = (
    "client-not-enrolled",
    "client-forbidden",
    "unsupported-authentication",
    "not-authorized-for-resource",
    "creditsdepleted",
    "usage-capped",
    "rate-limit",
    "invalid-request",
)


class XApiError(Exception):
    """An HTTP failure with no upstream response body in the error text."""


def has_oauth_credentials() -> bool:
    return all(os.getenv(name) for name in OAUTH_NAMES)


def request_x(
    path: str,
    *,
    method: str = "GET",
    payload: dict | None = None,
    verbose_if_failed: bool = False,
) -> dict[str, Any]:
    if not path.startswith("/2/"):
        raise ValueError("Expected a relative X API v2 endpoint")

    if not has_oauth_credentials():
        cmd = ["xurl", path] if method == "GET" else ["xurl", "-X", method, path]
        if payload is not None:
            cmd.extend(["-d", json.dumps(payload)])
        return run_xurl(cmd, verbose_if_failed=verbose_if_failed)

    auth = OAuth1(*(os.environ[name] for name in OAUTH_NAMES))
    response = requests.request(
        method,
        f"https://api.x.com{path}",
        json=payload,
        auth=auth,
        allow_redirects=False,
        timeout=(10, 60),
    )
    if 200 <= response.status_code < 300:
        return response.json()

    body = response.text.lower()
    reason = next((reason for reason in ERROR_REASONS if reason in body), None)
    suffix = f" [{reason}]" if reason else ""
    raise XApiError(f"HTTP {response.status_code}{suffix}")
