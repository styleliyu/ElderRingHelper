from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from elden_rag.application.entry_detail_service import (
    EntryDetailNotFound,
    EntryDetailService,
)
from elden_rag.application import (
    FacadeErrorCode,
    KnowledgeFacade,
    KnowledgeFacadeError,
    SearchService,
)
from elden_rag.domain.entry_detail import (
    EntryDetailRequest,
    WeaponSection,
)


def _response(
    entity_type: str,
    *,
    entity_id: str = "er:fixture:1",
    subcategory: str | None = None,
    profile: str = "local-full",
    public_only: bool = False,
    stats: list[dict[str, Any]] | None = None,
) -> Any:
    entity = {
        "entity_id": entity_id,
        "game_id": "Fixture:1",
        "entity_type": entity_type,
        "subcategory": subcategory or entity_type,
        "name_zh": "测试词条",
        "name_en": "Fixture Entry",
        "identity_id": None,
        "form_id": None,
        "identity_primary": False,
        "is_dlc": False,
        "description": None,
        "verification_status": "verified_by_game_id",
        "source_refs": [
            {
                "source_id": "local-source",
                "path": "D:/private/source.json",
                "record_ids": ["private-row"],
                "revision": "v1",
                "game_version": "1.17.1",
            }
        ],
    }
    return SimpleNamespace(
        build_id="fixture-build",
        profile=profile,
        repository=SimpleNamespace(
            public_only=public_only,
            manifest={
                "manifest_sha256": "a" * 64,
                "release_id": "fixture-release",
            },
        ),
        get_entity=lambda requested_id: SimpleNamespace(
            build_id="fixture-build",
            status="found",
            entity={**entity, "entity_id": requested_id},
            aliases=[{"alias": "Fixture"}],
            facts=[
                {
                    "fact_id": "fact:fixture",
                    "fact_type": "theme_tag",
                    "include_in_build": False,
                }
            ],
            stats=stats or [],
            acquisitions=[
                {
                    "acquisition_id": "acq:fixture",
                    "acquisition_type": "pickup",
                    "is_repeatable": False,
                    "requirements": {},
                    "source_refs": entity["source_refs"],
                }
            ],
            evidence=[
                {
                    "evidence_id": "evidence:fixture",
                    "evidence_type": "chunk",
                    "text": "fixture evidence",
                    "source_refs": entity["source_refs"],
                }
            ],
            relations=[],
            related_entities=[],
        ),
    )


@pytest.mark.parametrize(
    ("entity_type", "expected_kind", "expected_section"),
    [
        ("weapon", "weapon", "weapon"),
        ("armor", "armor", "armor"),
        ("sorcery", "sorcery", "spell"),
        ("character", "character", "relationship_summary"),
        ("material", "material", "material"),
        ("location", "location", "location"),
        ("item", "item", "evidence"),
        ("unrecognised_type", "unknown", "generic"),
    ],
)
def test_existing_entity_projection_routes_to_typed_sections(
    entity_type: str,
    expected_kind: str,
    expected_section: str,
) -> None:
    fake = _response(entity_type)
    detail = EntryDetailService(fake).get_detail("er:fixture:1")

    assert detail.entry.detail_kind == expected_kind
    assert expected_section in {section.kind for section in detail.sections}
    assert detail.sections[0].kind == "overview"
    assert detail.build_id == "fixture-build"
    assert detail.data_version == "sha256:" + "a" * 64


def test_existing_numeric_and_boolean_values_are_not_treated_as_missing() -> None:
    fake = _response(
        "weapon",
        stats=[
            {
                "game_version": "1.17.1",
                "context": "shared",
                "damage_types": {"physical": 0},
                "requirements": {"strength": 0},
                "weight": 0,
                "upgrade_level": 0,
                "source_refs": [{"source_id": "numeric-source", "revision": "v1"}],
            }
        ],
    )
    detail = EntryDetailService(fake).get_detail(
        EntryDetailRequest(entity_id="er:fixture:1")
    )
    section = next(item for item in detail.sections if item.kind == "weapon")
    assert isinstance(section, WeaponSection)
    assert section.availability == "available"
    assert section.data is not None
    stat = section.data.stats[0]
    assert stat.damage_types == {"physical": 0}
    assert stat.requirements == {"strength": 0}
    assert stat.weight == 0.0
    assert stat.upgrade_level == 0

    acquisition = next(item for item in detail.sections if item.kind == "acquisition")
    assert acquisition.data is not None
    assert acquisition.data.records[0].is_repeatable is False
    assert acquisition.data.records[0].requirements == {}


def test_public_profile_restricts_mechanics_without_local_fields() -> None:
    fake = _response(
        "weapon",
        profile="public-demo",
        public_only=True,
        stats=[
            {
                "game_version": "1.17.1",
                "context": "shared",
                "damage_types": {"physical": 99},
                "source_refs": [{"source_id": "local-param", "path": "D:/private"}],
            }
        ],
    )
    detail = EntryDetailService(fake).get_detail("er:fixture:1")
    weapon = next(item for item in detail.sections if item.kind == "weapon")
    assert weapon.availability == "restricted_by_profile"
    assert weapon.data is None
    wire = json.dumps(detail.model_dump(mode="json"), ensure_ascii=False).casefold()
    assert "private" not in wire
    assert "path" not in wire
    assert "record_id" not in wire


def test_unknown_entity_raises_a_specific_composition_error() -> None:
    fake = _response("weapon")
    fake.get_entity = lambda requested_id: SimpleNamespace(
        build_id="fixture-build",
        status="unknown_entity",
        entity=None,
    )
    with pytest.raises(EntryDetailNotFound):
        EntryDetailService(fake).get_detail("er:missing:1")


def test_unknown_subcategory_uses_the_generic_section() -> None:
    detail = EntryDetailService(
        _response("weapon", subcategory="mystery")
    ).get_detail("er:fixture:1")

    assert detail.entry.detail_kind == "unknown"
    assert [section.kind for section in detail.sections] == [
        "overview",
        "generic",
        "evidence",
    ]


def test_facade_exposes_typed_detail_and_maps_unknown_entries() -> None:
    from pathlib import Path

    from elden_rag.storage import ReadOnlyRepository

    root = Path(__file__).resolve().parents[3]
    repository = ReadOnlyRepository.open_current(root / "artifacts" / "rag")
    try:
        facade = KnowledgeFacade(SearchService(repository))
        detail = facade.get_entry_detail("er:weapon:9060000")
        assert detail.entry.name_en == "Moonveil"
        assert detail.sections[0].kind == "overview"

        with pytest.raises(KnowledgeFacadeError) as caught:
            facade.get_entry_detail("er:missing:1")
        assert caught.value.code is FacadeErrorCode.NOT_FOUND
    finally:
        repository.close()
