"""Classify player-visible differences and unresolved Convergence name bindings offline."""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from pathlib import Path
import re
from typing import Any

from elden_rag.application.diff_presentation import project_public_dataset_diff_section
from elden_rag.domain.entry_detail import DatasetDiffSection
from elden_rag.evaluation.baseline.inputs import read
from elden_rag.evaluation.comparison_inventory import Snapshot
from elden_rag.ingest.npc_table import read_npc_rows
from elden_rag.storage.comparison_source import ComparisonSource


_Table = Mapping[str, frozenset[str]]
_NAME = re.compile(r"convergence:NpcName:(\d+):\d+(?::en)?")
_PARAM = re.compile(r"convergence:NpcParam:(\d+)")


def _classify(base: frozenset[str], mod: frozenset[str]) -> str:
    if not base:
        return "missing_base" if mod else "neither_bound"
    if not mod:
        return "missing_mod"
    if len(base) != 1 or len(mod) != 1:
        return "multiple_instances"
    return "same_row_candidate" if base == mod else "different_row_candidate"


def audit_npc_candidate(
    base: Mapping[str, Any], mod: Mapping[str, Any], base_table: _Table, mod_table: _Table,
) -> dict[str, Any]:
    """Use each side's own source key. A name or row number alone never proves identity."""
    base_id = re.fullmatch(r"Npc:(\d+)", base.get("game_id") or "")
    sources = {ref["source_id"] for ref in mod["source_refs"]}
    names = {m[1] for key in sources if (m := _NAME.fullmatch(key))}
    if not base_id or len(names) != 1:
        raise ValueError("missing or ambiguous NPC name binding")
    mod_name, = names
    left = base_table.get(base_id[1], frozenset())
    right = mod_table.get(mod_name, frozenset())
    if right != {m[1] for key in sources if (m := _PARAM.fullmatch(key))}:
        raise ValueError("NpcParam row ownership mismatch")
    return {
        "base_name": base_id[1], "mod_name": mod_name,
        "base_instances": sorted(left), "mod_instances": sorted(right),
        "classification": _classify(left, right), "status": "partial", "approved": False,
    }


def _base_digest(root: Path, repo: ComparisonSource) -> str:
    file = (root / repo.manifest["build_manifest_path"]).resolve(strict=True)
    if not file.is_relative_to(root.resolve()):
        raise ValueError("base build manifest outside detail root")
    manifest = read(file)
    if (manifest["build_id"] != repo.build_id or manifest["database_sha256"] != repo.manifest["database_sha256"]
            or manifest["manifest_sha256"] != repo.manifest["manifest_sha256"]):
        raise ValueError("base build manifest mismatch")
    rows = [row for row in manifest["enemy_input_manifest"]["files"]
            if Path(row["path"]).name == "NpcParam.param.xml"]
    if len(rows) != 1:
        raise ValueError("expected one original NpcParam source")
    return rows[0]["sha256"]


def _differences(repo: ComparisonSource, dataset: str) -> tuple[dict, list[tuple[str, str]]]:
    counts: Counter[str] = Counter()
    membership = []
    for entity, raw, _ in repo.hints():
        section = DatasetDiffSection.model_validate_json(raw)
        data = section.data
        if not data or data.dataset_id != dataset:
            raise ValueError("foreign or missing comparison data")
        counts[data.status] += 1
        if data.status not in ("modified", "partial"):
            continue
        public = project_public_dataset_diff_section(
            section, entity_lookup=repo.get_entity, enrichments=repo.enrichments_for_entity,
        ).data
        assert public is not None
        if public.diff_items:
            counts[f"{data.status}.visible"] += 1
            if len(public.diff_items) > 10:
                counts[f"{data.status}.over_ten"] += 1
        else:
            counts[f"{data.status}.{public.coverage_kind or 'unspecified'}"] += 1
        if dataset == "convergence" and data.status == "partial" and public.coverage_kind == "text_checked":
            if data.paired_dataset_id != "eldenring" or not data.paired_entity_id:
                raise ValueError("missing base endpoint")
            membership.append((data.paired_entity_id, entity))
    return dict(counts), membership


def _bound_source(snapshot: Snapshot) -> ComparisonSource:
    if not snapshot.root:
        raise ValueError("audit requires a bound detail repository")
    repo = ComparisonSource.open_current(snapshot.root)
    if (repo.manifest["database_sha256"] != snapshot.publication.detail_sha256
            or repo.manifest["rag_baseline"]["database_sha256"] != snapshot.publication.rag_sha256):
        repo.close()
        raise ValueError("detail repository changed since discovery")
    return repo


def comparison_audit(stores: dict[str, Snapshot], *, base_npc: Path, mod_npc: Path) -> dict:
    summary = {}
    for ds, snapshot in stores.items():
        if ds not in ("eldenring", "convergence"):
            with _bound_source(snapshot) as repo:
                summary[ds], _ = _differences(repo, ds)
    base, mod = stores["eldenring"], stores["convergence"]
    with _bound_source(base) as original, _bound_source(mod) as target:
        summary["convergence"], pairs = _differences(target, "convergence")
        originals = original.get_entities_many(a for a, _ in pairs)
        targets = target.get_entities_many(b for _, b in pairs)
        assert base.root is not None
        base_hash = _base_digest(base.root, original)
    revisions = {
        source["revision"] for entity in targets.values() for source in entity["source_refs"]
        if _PARAM.fullmatch(source["source_id"])
    }
    if len(revisions) != 1 or not re.fullmatch(r"sha256:[a-f0-9]{64}", next(iter(revisions))):
        raise ValueError("unbound or mixed Convergence NpcParam revisions")
    mod_hash = revisions.pop().removeprefix("sha256:")
    left, right = read_npc_rows(base_npc, base_hash), read_npc_rows(mod_npc, mod_hash)
    rows = [
        {"base_entity": a, "mod_entity": b, **audit_npc_candidate(originals[a], targets[b], left, right)}
        for a, b in pairs
    ]
    return {
        "purpose": "private-review-only", "publications": [v.publication.model_dump() for v in stores.values()],
        "summary": {"differences": summary, "npc": Counter(r["classification"] for r in rows),
                    "distinct_name_keys": sum(r["base_name"] != r["mod_name"] for r in rows)},
        "base_sha256": base_hash, "mod_sha256": mod_hash, "rows": rows,
    }
