"""Verify a title-only correction against a legacy original-game candidate and local sources."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

from elden_rag.domain.evidence import DocumentSpan, EvidenceChunk
from elden_rag.domain.p0 import DocumentSource, SourceRef
from elden_rag.ingest.content_projection import digest
from elden_rag.ingest.original_skill_names import (
    BUNDLE, DIRECTORY, bound_original_messages, bound_text_source, stable_titles,
)


RULE = "original-reviewed-arts-title-v1"


@dataclass(frozen=True)
class TitleRepair:
    entity_id: str
    name_zh: str
    previous: EvidenceChunk
    title: EvidenceChunk
    original_refs: list[dict]
    revised_refs: list[dict]
    source_digest: str


def _parameters(root: Path, inputs: dict[str, str]) -> set[str]:
    raw = (root / "detail-structured/source_manifest.json").read_bytes()
    inputs["manifest"] = sha256(raw).hexdigest()
    manifest = json.loads(raw)
    source = manifest["canonical_source"]
    params = root / "eldenring-local-params"
    inputs["regulation"] = sha256((params / "regulation.bin").read_bytes()).hexdigest()
    xml = (params / "extracted/SwordArtsParam.param.xml").read_bytes()
    inputs["SwordArtsParam"] = sha256(xml).hexdigest()
    table, = (row for row in manifest["tables"] if row["name"] == "SwordArtsParam")
    if (manifest["schema_version"] != 1 or manifest["scope"] != "structured_entry_detail_non_rag"
            or str(source["regulation_version_code"]) != "11711000" or source["sha256"] != inputs["regulation"]
            or table["sha256"] != inputs["SwordArtsParam"]):
        raise ValueError("skill parameter release or source digest mismatch")
    document = ET.fromstring(xml)
    field, = document.findall("./fields/field[@name='textId']")
    rows = document.findall("./rows/row")
    by_id = {r.attrib["id"]: r.get("textId", field.get("defaultValue")) for r in rows}
    if len(by_id) != len(rows) or len(rows) != table["rows"]:
        raise ValueError("incomplete or ambiguous skill parameters")
    return {rid for rid, text in by_id.items() if rid == text and rid.isdecimal() and str(int(rid)) == rid}


def _chunk(
    owner: dict, parts: list[tuple[str, str]], sources: tuple[DocumentSource, ...], *, previous: bool,
) -> EvidenceChunk:
    key = digest({"owner": owner["entity_id"], "parts": parts,
                  "sources": [s.model_dump(mode="json") for s in sources]})
    text = "\n\n".join(value for _, value in parts)
    return EvidenceChunk(
        evidence_id="evidence:" + key[:32], chunk_id="chunk:" + key[:32],
        content_type="item_description" if previous else "other",
        category="物品原文" if previous else "skill_name", subcategory="skill",
        title=parts[0][1], text=text, language="en", document_ids=tuple(doc for doc, _ in parts),
        document_spans=tuple(DocumentSpan(document_id=doc, document_sequence=i, start=0, end=len(value))
                             for i, (doc, value) in enumerate(parts)),
        sequence_index=0, sequence_count=1, scene_id=None, speaker=None, entity_ids=(owner["entity_id"],),
        sources=sources, game_version=None, data_version="sha256:" + key,
        content_hash="sha256:" + sha256(text.encode()).hexdigest(),
        rule_version="original-ui-native-text-v1" if previous else RULE,
        is_dlc=owner["is_dlc"], publicly_releasable=False,
    )


def _document(directory: Path, family: str, rid: str, layer: int, license_text: str) -> tuple[str, DocumentSource]:
    suffix = f"_dlc0{layer}" if layer else ""
    filename = f"{family}{suffix}.fmg.xml"
    raw = (directory / filename).read_bytes()
    row, = (row for row in ET.fromstring(raw).findall("./entries/text") if row.get("id") == rid)
    return (row.text or "").strip(), DocumentSource(
        dataset="eldenring-local-game-en", file=f"{DIRECTORY}/{filename}", table=family + ".fmg",
        record_ids=(rid,), revision="sha256:" + sha256(raw).hexdigest(), license=license_text,
        repository_url=None, url="",
    )


def review_original_titles(
    sources: Path, *, dataset: str, release: str, lookup: Callable[[str], dict[str, Any] | None],
) -> list[TitleRepair]:
    """Only a fully attributable dummy title and dummy caption may be displaced together."""
    if dataset != "eldenring" or release != "1.17.1":
        raise ValueError("reviewed skill titles require the original 1.17.1 release")
    zh = sources / "eldenring-local-game/zhocn"
    en = sources / "eldenring-local-game-en/engus"
    inputs = {"zh": sha256((zh / BUNDLE).read_bytes()).hexdigest(),
              "en": sha256((en / BUNDLE).read_bytes()).hexdigest()}
    params = _parameters(sources, inputs)
    chinese, english = stable_titles(zh / DIRECTORY), stable_titles(en / DIRECTORY)
    repairs = []
    for rid in sorted(params & chinese.keys() & english.keys()):
        original, target = chinese[rid], english[rid]
        layer = target.dummy_layer
        if not layer or original.dummy_layer not in (0, layer):
            continue
        eid = f"er:skill:{rid}"
        owner = lookup(eid)
        if not owner or owner.get("name_en") != target.dummy_text:
            continue
        refs = owner["source_refs"]
        previous_id = f"original-ui-en:ArtsName:{rid}:{layer}"
        if (owner["entity_id"] != eid or owner["entity_type"] != "skill" or owner["game_id"] != f"SwordArts:{rid}"
                or owner["name_zh"] != original.name or owner["verification_status"] != "verified_by_game_id"
                or not bound_original_messages(refs, inputs["zh"], inputs["en"])
                or not bound_text_source(refs, previous_id, target.patch_digest)):
            raise ValueError("unverified original skill title or source")
        regulation, = (ref for ref in refs if ref["source_id"] == "local_regulation")
        if (regulation["kind"] != "fact" or regulation["revision"] != "sha256:" + inputs["regulation"]
                or not regulation["license"] or regulation["usage_restrictions"] not in (
                    "local-only", "仅限用户个人学习和本地 RAG；不要分发 regulation.bin 或提取后的完整参数。")):
            raise ValueError("unverified local skill parameter source")
        prior, = (ref for ref in refs if ref["source_id"] == previous_id)
        old_title, title_source = _document(en / DIRECTORY, "ArtsName", rid, layer, prior["license"])
        caption, caption_source = _document(en / DIRECTORY, "ArtsCaption", rid, layer, prior["license"])
        name, source = _document(en / DIRECTORY, "ArtsName", rid, 0, prior["license"])
        if (old_title != target.dummy_text or name != target.name or caption.casefold() not in {"dummy", "dlc dummy"}
                or prior["path"] != f"local://original/{title_source.file}#id={rid}"):
            raise ValueError("legacy native evidence is not exclusively placeholder text")
        previous = _chunk(
            owner, [(previous_id, old_title), (f"original-ui-en:ArtsCaption:{rid}:{layer}", caption)],
            (title_source, caption_source), previous=True,
        )
        source_id = f"original-ui-en:ArtsName:{rid}:0"
        if any(ref["source_id"] == source_id for ref in refs):
            raise ValueError("duplicate native title source")
        replacement = SourceRef.model_validate({
            **prior, "source_id": source_id, "revision": source.revision,
            "path": f"local://original/{source.file}#id={rid}",
        }).model_dump(mode="json")
        revised = [replacement if ref["source_id"] == previous_id else ref for ref in refs]
        title = _chunk(owner, [(source_id, name)], (source,), previous=False)
        binding = digest([inputs, original.files, target.files, previous.data_version, title.data_version, revised])
        repairs.append(TitleRepair(eid, original.name, previous, title, refs, revised, binding))
    if not repairs:
        raise ValueError("no fully verified original skill title corrections")
    return repairs
