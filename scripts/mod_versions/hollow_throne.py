"""Read the documented Hollow Throne edition, independently of uploaded files."""
from __future__ import annotations

from collections.abc import Callable
from datetime import date
from html.parser import HTMLParser
import re


GUIDE = "https://thehollowthrone.top/"
_VERSION = r"[0-9]{1,3}(?:\.[0-9]{1,3}){2}"


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.skip = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "template", "noscript"}:
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style", "template", "noscript"} and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def inspect_guide(fetch: Callable[[str], bytes]) -> dict[str, str]:
    """Require matching banner and guide table. A guide date does not identify an archive."""
    try:
        parser = _Text()
        parser.feed(fetch(GUIDE).decode("utf-8-sig"))
        parser.close()
        text = " ".join(" ".join(parser.parts).split())
        banners = set(re.findall(rf"\bv({_VERSION})\s*·\s*Transient Moon\b", text))
        versions = set(re.findall(
            rf"版\s*本\s*[：:]\s*({_VERSION})\s*[(（]([0-9]{{4}}\.[0-9]{{1,2}}\.[0-9]{{1,2}})[)）]", text,
        ))
        (version, label), = versions
        if banners != {version} or "重回巅峰" not in text:
            raise ValueError
        issued = date(*map(int, label.split(".")))
        return {"version": version, "edition_date": issued.isoformat()}
    except (ValueError, OSError, TypeError):
        raise ValueError("Hollow Throne author guide could not be verified") from None
