"""Bounded, public metadata reads. Never pass local input or registry values to this client."""
from __future__ import annotations

from urllib import request
from http.client import HTTPException

from .convergence import is_convergence_url
from .hollow_throne import GUIDE


_MAX_BYTES = 2 * 1024 * 1024


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch_metadata(url: str) -> bytes:
    if url != GUIDE and not is_convergence_url(url):
        raise ValueError("unsupported metadata endpoint")
    accept = "text/html" if url == GUIDE else "application/json"
    req = request.Request(url, headers={"Accept": accept, "User-Agent": "ElderRingHelper (release metadata)"})
    try:
        opener = request.build_opener(_NoRedirect())
        with opener.open(req, timeout=15) as response:
            if (response.status != 200 or response.url != url or response.headers.get_content_type() != accept
                    or response.headers.get("Content-Encoding", "identity") != "identity"):
                raise ValueError("unexpected metadata response")
            body = response.read(_MAX_BYTES + 1)
            if not 0 < len(body) <= _MAX_BYTES:
                raise ValueError("invalid response size")
            return body
    except (OSError, HTTPException, ValueError):
        raise ValueError("metadata endpoint unavailable or invalid") from None
