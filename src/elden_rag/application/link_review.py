"""Local inspection of existing skill links. No changes to the reader's projections."""
from __future__ import annotations

from collections.abc import Iterator
import hashlib
import json
from typing import Any

from elden_rag.application.catalog import CatalogService
from elden_rag.application.entry_links import LinkBinding, LinkKind, _binding, _visible_pair
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.overlay import expand_source_refs_list
from elden_rag.storage.skill_owners import _has_fact_sources


class ReviewError(ValueError):
    """A user-correctable error without private source material."""


def digest(value: object) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _members(catalog: CatalogService, *kinds: str) -> set[str]:
    return {
        member for article, members in catalog.member_ids.items()
        if len(types := catalog.article_types.get(article, ())) == 1 and types[0] in kinds
        for member in members
    }


def links(
    catalog: CatalogService, dataset: str, kind: LinkKind,
) -> Iterator[LinkBinding]:
    """Use the reader's unpaged member sets and its exact edge keys in both directions."""
    repo = catalog.repository
    if repo.public_only or repo.is_mod_guide or repo.build_id != catalog.build_id:
        raise ReviewError("需要同版的本机游戏详情库和目录")
    compatible = kind == "ash_compatible"
    outgoing = repo.skill_bindings(_members(catalog, "weapon", "shield"), incoming=False, compatible=compatible)
    incoming = repo.skill_bindings(_members(catalog, "skill"), incoming=True, compatible=compatible)
    if outgoing is None and incoming is None:
        return
    if outgoing is None or incoming is None:
        raise ReviewError("只有一个方向可读，不能生成审核候选")
    forward = {row for row in outgoing if _visible_pair(catalog, row)}
    reverse = {row for row in incoming if _visible_pair(catalog, row)}
    if forward != reverse:
        raise ReviewError("装备与战技的正反向成员关系不一致")
    if compatible:
        ashes = repo.skill_bindings(_members(catalog, "ash_of_war"), incoming=True, compatible=True)
        if ashes is None or {row for row in ashes if _visible_pair(catalog, row)} != forward:
            raise ReviewError("战灰与战技反查结果不一致")
    for row in sorted(forward, key=lambda r: (r.weapon_id, r.hit.skill_id, r.hit.ash_id or "")):
        yield _binding(dataset, catalog, row)


def endpoint(catalog: CatalogService, member: str) -> dict[str, Any]:
    article = catalog.article_for_member(member)
    if not article or member not in catalog.member_ids[article]:
        raise ReviewError("本版目录找不到对应成员")
    return {
        "member_id": member, "article_id": article, "type": catalog.article_types[article][0],
        "title": catalog.article_names[article], "title_en": catalog.article_names_en.get(article),
    }


def describe(catalog: CatalogService, binding: LinkBinding) -> dict[str, Any]:
    return {
        "edge": binding.edge_id, "kind": "ash_compatible" if binding.ash_id else "built_in",
        "weapon": endpoint(catalog, binding.weapon_id), "skill": endpoint(catalog, binding.skill_id),
        "ash": endpoint(catalog, binding.ash_id) if binding.ash_id else None,
    }


def _references(repo: DetailReadOnlyRepository, row: dict) -> list[dict]:
    refs = expand_source_refs_list(row["source_refs"], getattr(repo, "_overlay_source_defaults", None))
    if not _has_fact_sources(json.dumps(refs, allow_nan=False)):
        raise ReviewError("缺少本机可读的事实来源")
    return refs


def evidence(repo: DetailReadOnlyRepository, binding: LinkBinding) -> dict[str, Any]:
    """Include the actual default slot behind a compatible ash and any parameter fallback."""
    rows = repo.skills_for_weapon(binding.weapon_id)
    defaults = []
    matches = []
    for row in rows:
        if (row["build_id"] != repo.build_id or row["weapon_entity_id"] != binding.weapon_id
                or row["resolution_status"] != "resolved"):
            continue
        if (row["slot_role"] == "default_active" and row["binding_kind"] in {"built_in", "variant"}
                and row["is_primary"] and row["is_default"]):
            defaults.append(row)
        elif (binding.ash_id and row["slot_role"] == "compatible_candidate"
              and row["binding_kind"] == "ash_compatible" and not row["is_default"] and not row["is_primary"]
              and row["is_replaceable"] and (row["compatibility_category"] or "").strip()
              and row["skill_entity_id"] == binding.skill_id and binding.ash_id in row["gem_entity_ids"]):
            matches.append(row)
    if len(defaults) != 1 or (binding.ash_id and (len(matches) != 1 or not defaults[0]["is_replaceable"])):
        raise ReviewError("无法唯一定位默认槽或可装战灰记录")
    if not binding.ash_id and defaults[0]["skill_entity_id"] != binding.skill_id:
        raise ReviewError("默认战技与成员不符")
    fields = (
        "relation_id", "build_id", "weapon_entity_id", "skill_entity_id", "binding_kind", "slot_role",
        "is_primary", "is_default", "is_replaceable", "compatibility_category", "resolution_status", "gem_entity_ids",
    )
    records = [
        {**{key: row[key] for key in fields}, "source_refs": _references(repo, row)}
        for row in defaults + matches
    ]
    parameters = []
    if binding.replacement_basis == "infusion_enabled":
        for row in repo.detail_records_for_entities([binding.weapon_id])[binding.weapon_id]:
            if row["detail_kind"] not in {"weapon", "shield"}:
                continue
            if (row["build_id"] != repo.build_id or row["entity_id"] != binding.weapon_id
                    or row["computed"].get("inputs", {}).get("infusion_enabled") is not True):
                raise ReviewError("替换条件无法从本版装备参数复原")
            parameters.append({
                "detail_record_id": row["detail_record_id"], "infusion_enabled": True,
                "source_refs": _references(repo, row),
            })
        if not parameters:
            raise ReviewError("缺少对应的装备参数")
    return {"weapon_skill_relations": records, "detail_records": parameters}
