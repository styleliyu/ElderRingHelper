import pytest

from elden_rag.domain.multimodal import IconBinding, IconCatalog, IconHit, VisualBuild


BUILD = VisualBuild(
    dataset_id="example", rag_build_id="rag-1", detail_build_id="detail-1",
    image_manifest_sha256="a" * 64, mapping_manifest_sha256="b" * 64,
)
SWORD = IconBinding(build=BUILD, asset_sha256="1" * 64, entity_id="first", entity_type="weapon")
SKILL = IconBinding(build=BUILD, asset_sha256="1" * 64, entity_id="second", entity_type="skill")
AXE = IconBinding(build=BUILD, asset_sha256="2" * 64, entity_id="third", entity_type="weapon")


def hit(binding: IconBinding, *, named: bool = False) -> IconHit:
    return IconHit(
        build=binding.build, asset_sha256=binding.asset_sha256,
        matched_entity_id=binding.entity_id if named else None,
    )


@pytest.mark.parametrize("change", [
    {"dataset_id": "another"},
    {"rag_build_id": "rag-2"},
    {"detail_build_id": "detail-2"},
    {"image_manifest_sha256": "c" * 64},
    {"mapping_manifest_sha256": None},
])
def test_foreign_bindings_and_stale_hits_cannot_reuse_an_identical_icon(change: dict) -> None:
    other = SWORD.model_copy(update={"build": BUILD.model_copy(update=change)})
    with pytest.raises(ValueError, match="release"):
        IconCatalog(BUILD, [other])
    catalog = IconCatalog(BUILD, [SWORD])
    assert catalog.group_hits([hit(other, named=True), hit(other)], limit=2) == ()


def test_shared_icon_preserves_the_matched_entry_and_counts_once() -> None:
    catalog = IconCatalog(BUILD, [SWORD, SKILL, AXE])
    groups = catalog.group_hits([hit(SKILL, named=True), hit(SWORD), hit(AXE)], limit=2)
    assert [group.entries for group in groups] == [(SKILL, SWORD), (AXE,)]


def test_hidden_name_cannot_match_another_entry_even_on_the_same_icon() -> None:
    catalog = IconCatalog(BUILD, [SWORD, SKILL, AXE])
    hits = [hit(SKILL, named=True), hit(AXE), hit(SWORD)]
    assert catalog.group_hits(hits, limit=1, entity_types={"weapon"})[0].entries == (AXE,)
    assert catalog.group_hits(hits, limit=1, allowed_ids={"first"})[0].entries == (SWORD,)
    assert not catalog.group_hits(hits, limit=2, entity_types={"weapon"}, allowed_ids={"second"})
    assert not catalog.group_hits(hits, limit=1, allowed_ids=set())
    assert not catalog.group_hits(hits, limit=1, entity_types=set())


def test_identical_variant_collapses_but_distinct_picture_keeps_its_label() -> None:
    same = SWORD.model_copy(update={"variant": "same"})
    alt = SWORD.model_copy(update={"variant": "other", "asset_sha256": "3" * 64})
    catalog = IconCatalog(BUILD, [same, alt, SWORD, same])
    groups = catalog.group_hits([hit(AXE), hit(alt), hit(SWORD)], limit=3)
    assert [group.entries for group in groups] == [(alt,), (SWORD,)]
    with pytest.raises(ValueError, match="limit"):
        catalog.group_hits([], limit=0)


def test_conflicting_categories_for_one_entity_fail_closed() -> None:
    with pytest.raises(ValueError, match="category"):
        IconCatalog(BUILD, [SWORD, SWORD.model_copy(update={"entity_type": "skill"})])
