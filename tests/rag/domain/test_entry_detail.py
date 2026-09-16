from __future__ import annotations

import pytest
from pydantic import ValidationError

from elden_rag.domain.entry_detail import (
    AvailabilityStatus,
    DetailContext,
    DetailSourceRef,
    DetailStat,
    EntryDetail,
    EntryDetailLinks,
    EntryDetailSection,
    EntryIdentity,
    OverviewData,
    OverviewSection,
    WeaponData,
    WeaponSection,
)


def _source() -> DetailSourceRef:
    return DetailSourceRef(source_id="fixture", revision="v1")


def _context() -> DetailContext:
    return DetailContext(
        game_version="1.17.1",
        context="shared",
        upgrade_level=0,
        affinity=None,
    )


def test_detail_sections_are_a_strict_discriminated_union() -> None:
    section: EntryDetailSection = WeaponSection(
        availability="available",
        context=_context(),
        source_refs=(_source(),),
        data=WeaponData(
            equipment_type="weapon",
            stats=(
                DetailStat(
                    damage_types={"physical": 0},
                    requirements={"strength": 0},
                    weight=0.0,
                    upgrade_level=0,
                ),
            ),
        ),
    )
    detail = EntryDetail(
        build_id="fixture-build",
        data_version="sha256:fixture",
        profile="local-full",
        entry=EntryIdentity(
            entity_id="er:weapon:1",
            entity_type="weapon",
            subcategory="weapon",
            detail_kind="weapon",
            name_en="Fixture Weapon",
            is_dlc=False,
        ),
        sections=(
            OverviewSection(
                availability="available",
                context=_context(),
                source_refs=(_source(),),
                data=OverviewData(description=None),
            ),
            section,
        ),
        links=EntryDetailLinks(
            self="/v1/entries/er%3Aweapon%3A1/detail",
            relations="/v1/entries/er%3Aweapon%3A1/relations",
            crafting="/v1/entries/er%3Aweapon%3A1/crafting",
            legacy_entity="/v1/entities/er%3Aweapon%3A1",
        ),
    )

    assert isinstance(detail.sections[1], WeaponSection)
    assert detail.sections[1].data is not None
    assert detail.sections[1].data.stats[0].requirements == {"strength": 0}
    assert detail.sections[1].data.stats[0].weight == 0.0

    with pytest.raises(ValidationError):
        WeaponSection(
            availability="available",
            context=_context(),
            source_refs=(_source(),),
            data=WeaponData(stats=()),
            unexpected="rejected",
        )

    with pytest.raises(ValidationError):
        EntryDetail.model_validate(
            {
                **detail.model_dump(mode="python"),
                "sections": [
                    {
                        "kind": "weapon",
                        "availability": "available",
                        "context": _context().model_dump(),
                        "source_refs": [_source().model_dump()],
                        "data": {"spell_type": "sorcery", "stats": []},
                    }
                ],
            }
        )


@pytest.mark.parametrize(
    "availability",
    [
        "available",
        "no_data",
        "not_applicable",
        "restricted_by_profile",
        "unsupported_version",
    ],
)
def test_section_availability_keeps_unavailable_data_explicit(
    availability: AvailabilityStatus,
) -> None:
    if availability == "available":
        section = WeaponSection(
            availability=availability,
            context=_context(),
            source_refs=(_source(),),
            data=WeaponData(stats=(DetailStat(),)),
        )
        assert section.data is not None
    else:
        section = WeaponSection(
            availability=availability,
            context=_context(),
            data=None,
            source_refs=(),
        )
        assert section.data is None

    assert section.availability == availability


def test_source_reference_does_not_accept_local_path_or_record_fields() -> None:
    with pytest.raises(ValidationError):
        DetailSourceRef(
            source_id="fixture",
            path="D:/private/regulation.bin",
        )
    with pytest.raises(ValidationError):
        DetailSourceRef(
            source_id="fixture",
            record_ids=("row-1",),
        )
