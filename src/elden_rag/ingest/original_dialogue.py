"""Bind optional dialogue content to the user's current extracted FMG text."""
from __future__ import annotations

import hashlib
from pathlib import Path
import xml.etree.ElementTree as ET


def read_original_dialogue(root: Path) -> tuple[dict[str, str], dict[int, str], dict[int, str], dict]:
    documents, dialogue, menus, manifest = {}, {}, {}, {}
    for base, index in (("TalkMsg", dialogue), ("EventTextForTalk", menus)):
        for suffix in ("", "_dlc01", "_dlc02"):
            path = root / f"{base}{suffix}.fmg.xml"
            raw = path.read_bytes()
            manifest[path.name] = hashlib.sha256(raw).hexdigest()
            for node in ET.fromstring(raw).findall("./entries/text"):
                text = node.text or ""
                if not text or text == "%null%":
                    continue
                number = int(node.attrib["id"])
                key = f"game-zh:{base}{suffix}:{number}"
                documents[key] = text
                if number in index and documents[index[number]] != text:
                    raise ValueError(f"conflicting current-game text ID: {base}:{number}")
                index[number] = key
    return documents, dialogue, menus, manifest


def read_original_lore(root: Path) -> tuple[dict[str, str], dict[str, str], dict]:
    documents, titles, manifest = {}, {}, {}
    for path in sorted(root.glob("*Caption*.fmg.xml")):
        raw = path.read_bytes()
        manifest[path.name] = hashlib.sha256(raw).hexdigest()
        name_path = path.with_name(path.name.replace("Caption", "Name"))
        names = {}
        if name_path.exists():
            name_raw = name_path.read_bytes()
            manifest[name_path.name] = hashlib.sha256(name_raw).hexdigest()
            names = {n.get("id"): n.text for n in ET.fromstring(name_raw).findall("./entries/text")}
        table = path.name.removesuffix(".fmg.xml")
        for node in ET.fromstring(raw).findall("./entries/text"):
            if not node.text or node.text == "%null%":
                continue
            key = f"game-zh:{table}:{node.attrib['id']}"
            documents[key] = node.text
            titles[key] = names.get(node.attrib["id"]) or table
    return documents, titles, manifest
