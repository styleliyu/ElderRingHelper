"""Bind the Param tree and its source revision to one byte stream."""
from hashlib import sha256
from pathlib import Path
import xml.etree.ElementTree as ET


def read_param_xml(path: Path) -> tuple[ET.Element, str]:
    parser = ET.XMLParser()
    digest = sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(65536), b""):
            digest.update(block)
            parser.feed(block)
    return parser.close(), digest.hexdigest()
