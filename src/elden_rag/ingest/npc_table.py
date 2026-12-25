"""Read name-to-instance membership from an identified game parameter table."""
from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile


_MEMBER = "decoded/regulation-bin/NpcParam.param.xml"


def _contents(source: Path) -> bytes:
    if source.suffix.lower() != ".zip":
        return source.read_bytes()
    try:
        with ZipFile(source) as archive:
            members = [item for item in archive.infolist() if ("/" + item.filename).endswith("/" + _MEMBER)]
            if len(members) != 1:
                raise ValueError("expected exactly one decoded NpcParam table in archive")
            return archive.read(members[0])
    except BadZipFile as exc:
        raise ValueError("invalid NPC source archive") from exc


def read_npc_rows(source: Path, expected_sha256: str) -> dict[str, frozenset[str]]:
    """Preserve every instance of a name, including distinct rows with identical values."""
    raw = _contents(source)
    if sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("NpcParam source digest mismatch")
    rows: dict[str, set[str]] = defaultdict(set)
    parameters: set[str] = set()
    default = None
    header: dict[str, str | None] = {}
    try:
        for _, node in ET.iterparse(BytesIO(raw)):
            if node.tag in {"filename", "type"}:
                header[node.tag] = node.text
            elif node.tag == "field" and node.get("name") == "nameId":
                default = node.get("defaultValue", "-1")
            elif node.tag == "row":
                identity = node.attrib["id"]
                if identity in parameters:
                    raise ValueError("duplicate NpcParam instance")
                parameters.add(identity)
                name = node.get("nameId", default)
                if name is not None and int(name) > 0:
                    rows[name].add(identity)
            node.clear()
    except ET.ParseError as exc:
        raise ValueError("unreadable NpcParam table") from exc
    if header != {"filename": "NpcParam.param", "type": "NPC_PARAM_ST"} or not parameters or default is None:
        raise ValueError("invalid NpcParam layout")
    return {k: frozenset(v) for k, v in rows.items()}
