import pytest

from elden_rag.domain.dataset import (
    Address, Evidence, Fact, Icon, Inherit, Mapping, Publication, Release, Slot, effective,
)

BASE = Release(game="eldenring", dataset="eldenring", release="1")
MOD = Release(game="eldenring", dataset="sample", release="2")
PUB = Publication(identity=MOD, baseline=BASE, scope="overlay", languages=("zh",),
                  label_en="Example", rag_sha256="a"*64, detail_sha256="b"*64)
TARGET = Address(owner=MOD, entity="weapon:1")
SOURCE = Address(owner=BASE, entity="weapon:1")
PROOF = Evidence(owner=MOD, source="review", revision="2", locator="row 1",
                 license="test", uses=("local", "display"), reviewed=True)
MATCH = Mapping(target=TARGET, original=SOURCE, status="matched", proof=PROOF)
SLOT = Slot(field="weight", form="normal", affinity="plain", level=0, context="shared", unit="weight")
ZERO = Fact(address=SOURCE, slot=SLOT, state="known", value=0, evidence=PROOF.model_copy(update={"owner": BASE}))
RULE = Inherit(slot=SLOT, proof=PROOF)


def test_zero_is_explicit_and_inheritance_is_opt_in():
    assert effective(PUB, MATCH, [], [ZERO], []) == {}
    assert effective(PUB, MATCH, [], [ZERO], [RULE]) == {SLOT: ZERO}
    unknown = Fact(address=TARGET, slot=SLOT, state="unknown", evidence=PROOF)
    assert effective(PUB, MATCH, [unknown], [ZERO], [])[SLOT].value is None
    with pytest.raises(ValueError):
        effective(PUB, MATCH, [unknown], [ZERO], [RULE])
    with pytest.raises(ValueError):
        effective(PUB, MATCH, [unknown, unknown], [], [])
    with pytest.raises(ValueError):
        Fact(address=TARGET, slot=SLOT, state="absent", value=0, evidence=PROOF)


@pytest.mark.parametrize("change", [{"level": 1}, {"context": "pvp"}, {"route": "shop"},
                                     {"affinity": "fire"}, {"form": "other"}, {"unit": "kg"}])
def test_never_merge_configurations(change):
    with pytest.raises(ValueError):
        effective(PUB, MATCH, [], [ZERO], [Inherit(slot=SLOT.model_copy(update=change), proof=PROOF)])


@pytest.mark.parametrize("status", ["unknown", "removed", "new"])
def test_row_id_reuse_is_not_identity(status):
    mapping = Mapping(target=TARGET, status=status, proof=PROOF, original=SOURCE if status == "removed" else None)
    with pytest.raises(ValueError):
        effective(PUB, mapping, [], [ZERO], [RULE])


def test_wrong_release_or_unreviewed_mapping_rejected():
    with pytest.raises(ValueError):
        Publication.model_validate({**PUB.model_dump(), "baseline": None})
    with pytest.raises(ValueError):
        MATCH.validate_for(PUB.model_copy(update={"baseline": BASE.model_copy(update={"release": "3"})}))
    for proof in [None, ZERO.evidence, PROOF.model_copy(update={"reviewed": False})]:
        with pytest.raises(ValueError):
            MATCH.model_copy(update={"proof": proof}).validate_for(PUB)
    with pytest.raises(ValueError):
        effective(PUB.model_copy(update={"scope": "excerpt"}), MATCH, [], [ZERO], [RULE])


def test_shared_icon_requires_local_targets_and_display_permission():
    icon = Icon(asset="a", kind="original", sha256="a"*64, width=16, height=16, alpha=True, evidence=PROOF)
    icon.bind(MOD, {"a", "b"}, {"a", "b"})
    with pytest.raises(ValueError):
        icon.bind(BASE, {"a"}, {"a"})
    with pytest.raises(ValueError):
        icon.bind(MOD, {"a"}, {"b"})
    with pytest.raises(ValueError):
        icon.model_copy(update={"evidence": PROOF.model_copy(update={"uses": ("local",)})}).bind(MOD, {"a"}, {"a"})
