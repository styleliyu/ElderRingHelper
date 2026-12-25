"""Validate a release on an isolated local server, without visiting any advertised URL."""

from __future__ import annotations

import argparse
from contextlib import closing
import http.client
import json
from pathlib import Path
import sys

from elden_rag.evaluation.catalog_release import available_versions, expectations
from elden_rag.evaluation.public_discovery import PublicPageError, require
from elden_rag.evaluation.public_pages import check_public_pages


def _read(connection: http.client.HTTPConnection, path: str, body: dict | None = None) -> bytes:
    require(path.startswith("/") and not path.startswith("//") and ".." not in path
            and (body is None or path.endswith("/v1/catalog")), "request_path")
    headers = {"Accept-Encoding": "identity"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("ascii")
    connection.request("POST" if body else "GET", path, data, headers)
    with connection.getresponse() as response:
        require(response.status == 200 and response.getheader("Location") is None, f"http_{response.status}")
        require(response.getheader("Content-Encoding", "identity") == "identity", "unexpected_encoding")
        mime = response.headers.get_content_type()
        if path.endswith(".xml"):
            require(mime in {"application/xml", "text/xml"}, "xml_type")
            limit = 52_428_800
        else:
            expected = "application/json" if "/v1/" in path else "text/plain" if path.endswith(".txt") else "text/html"
            require(mime == expected, "response_type")
            limit = 8 * 1024 * 1024
        raw = response.read(limit + 1)
        require(0 < len(raw) <= limit, "response_size")
        return raw


def main(args: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, type=int, help="Isolated HTTP service on 127.0.0.1")
    parser.add_argument("--public-base-url", help="Expected advertised HTTPS base, including an optional path prefix")
    parser.add_argument("--catalog-version", choices=available_versions(), default="player-v4")
    parser.add_argument("--guide-pin", action="append", type=Path, default=[])
    parser.add_argument("--all-guides", action="store_true", help="Check every guide article in both languages")
    options = parser.parse_args(args)
    if not 1 <= options.port <= 65535:
        parser.error("Invalid port")
    try:
        spec = expectations(options.catalog_version, guide_pins=tuple(options.guide_pin))
        require("baseline" in spec, "full_catalog_required")
        with closing(http.client.HTTPConnection("127.0.0.1", options.port, timeout=30)) as connection:
            def read(path: str, body: dict | None = None) -> bytes:
                return _read(connection, path, body)

            output = check_public_pages(
                read, spec, public_base_url=options.public_base_url or f"http://127.0.0.1:{options.port}",
                all_guides=options.all_guides,
            )
    except (OSError, ValueError, http.client.HTTPException) as error:
        code = str(error) if isinstance(error, PublicPageError) else type(error).__name__
        print(json.dumps({"passed": False, "error": code}), file=sys.stderr)
        return 1
    print(json.dumps(output, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
