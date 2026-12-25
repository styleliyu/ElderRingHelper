"""Recover a stable title hidden by a pure DLC dummy in the same authorized message bundle."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import xml.etree.ElementTree as ET

from elden_rag.ingest.tht_placeholders import is_placeholder_text


BUNDLE = "item_dlc02.msgbnd.dcx"
DIRECTORY = "item_dlc02-msgbnd-dcx"
_LOCAL_USAGE = ("local-only", "仅限用户个人学习和本地 RAG；不得重新分发游戏文本。")


def bound_text_source(refs: list[dict], source: str, digest: str) -> bool:
    matching = [ref for ref in refs if ref.get("source_id") == source]
    if len(matching) != 1:
        return False
    ref = matching[0]
    return (ref.get("kind") == "fact" and ref.get("revision") == "sha256:" + digest
            and bool(ref.get("license")) and ref.get("usage_restrictions") in _LOCAL_USAGE)


def bound_original_messages(refs: list[dict], zh_digest: str, en_digest: str) -> bool:
    return (bound_text_source(refs, "local_game_zh_text", zh_digest)
            and bound_text_source(refs, "local_game_en_text", en_digest))


@dataclass(frozen=True)
class StableTitle:
    name: str
    dummy_layer: int
    dummy_text: str | None
    files: dict[str, str]

    @property
    def patch_digest(self) -> str:
        return self.files[f"ArtsName_dlc0{self.dummy_layer}.fmg.xml"]


def stable_titles(directory: Path) -> dict[str, StableTitle]:
    """Keep only unambiguous layer-0 titles. An empty patch explicitly removes the title."""
    layers: list[dict[str, list[str]]] = []
    files: dict[str, str] = {}
    for suffix in ("", "_dlc01", "_dlc02"):
        path = directory / f"ArtsName{suffix}.fmg.xml"
        if not path.is_file():
            return {}
        raw = path.read_bytes()
        files[path.name] = sha256(raw).hexdigest()
        rows: dict[str, list[str]] = defaultdict(list)
        for node in ET.fromstring(raw).findall("./entries/text"):
            if node.text != "%null%":
                rows[node.attrib["id"]].append((node.text or "").strip())
        layers.append(rows)
    result: dict[str, StableTitle] = {}
    for rid, base in layers[0].items():
        if len(base) != 1 or is_placeholder_text(base[0]):
            continue
        last, patch = 0, None
        for index, layer in enumerate(layers[1:], start=1):
            if rid not in layer:
                continue
            values = layer[rid]
            if len(values) != 1:
                break
            if values[0].casefold() in {"dummy", "dlc dummy"}:
                last, patch = index, values[0]
            elif values[0] == base[0]:
                last, patch = 0, None
            else:
                break
        else:
            result[rid] = StableTitle(base[0], last, patch, files)
    return result


def original_skill_titles(zh: Path, en: Path, refs: list[dict]) -> dict[str, tuple[str, str]]:
    containers = (zh.parent / BUNDLE, en.parent / BUNDLE)
    if not all(path.is_file() for path in containers):
        return {}
    if not bound_original_messages(refs, *(sha256(path.read_bytes()).hexdigest() for path in containers)):
        return {}
    left, right = stable_titles(zh), stable_titles(en)
    return {
        rid: (left[rid].name, right[rid].name) for rid in left.keys() & right.keys()
        if left[rid].dummy_layer or right[rid].dummy_layer
    }
