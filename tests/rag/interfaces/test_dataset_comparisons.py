from __future__ import annotations

from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from elden_rag.domain.dataset import Address, Evidence, Fact, Mapping, Publication, Release, Slot
from elden_rag.evaluation.build.comparisons import build_comparisons
from elden_rag.evaluation.comparison_inventory import Snapshot, inventory
from elden_rag.ingest.comparison_review import ComparisonReview
from elden_rag.interfaces.comparison_routes import install_comparisons, install_comparison_route


WEIGHT = Slot(field="weight", form="base", affinity="standard", context="shared", level=0, unit="weight")
FP = WEIGHT.model_copy(update={"field": "fp_cost", "unit": "fp"})


def publication(ds, base=None):
    return Publication(identity=Release(game="eldenring", dataset=ds, release="version-" + ds),
                       baseline=base, scope="excerpt", languages=("zh-CN", "en"), label_en=ds,
                       rag_sha256="f"*64, detail_sha256="a"*64)


def proof(owner, display=True):
    return Evidence(owner=owner, source="private-table", locator="private-row", revision="test-revision",
                    license="test", uses=("local", "display") if display else ("local",), reviewed=True)


def address(pub, entity="sword"):
    return Address(owner=pub.identity, entity=entity)


def review():
    base = publication("eldenring")
    first, second = [publication(name, base.identity) for name in ("first", "second")]
    links = [
        Mapping(target=address(mod, eid), original=address(base), status=status, proof=proof(mod.identity, visible))
        for mod, eid, status, visible in [
            (first, "blade", "matched", True), (first, "hidden", "matched", False),
            (first, "split", "matched", True), (second, "gone", "removed", True),
        ]
    ]
    facts = [
        Fact(address=address(p, eid), slot=slot, state="known", value=value, evidence=proof(p.identity, display))
        for p, eid, slot, value, display in [
            (base, "sword", WEIGHT, 0, True), (first, "blade", WEIGHT, 4, True),
            (base, "sword", FP, 5, True), (first, "blade", FP, 10, False),
        ]
    ]
    return ComparisonReview(schema_version=1, base=base, mods=(first, second), slots=(WEIGHT, FP),
                            mappings=tuple(links), facts=tuple(facts))


def sources(plan):
    stores = {}
    for pub, ids in zip((plan.base, *plan.mods), (("sword",), ("blade", "hidden", "split"), ("other",)), strict=True):
        names = frozenset(ids)
        stores[pub.identity.dataset] = Snapshot(pub, names, names, {})
    return stores


def package(tmp_path, plan, stores=None):
    source = tmp_path / "review.json"
    source.write_text(plan.model_dump_json(), encoding="utf-8")
    root = tmp_path / "package"
    digest, count = build_comparisons(
        source, root, approved_review=sha256(source.read_bytes()).hexdigest(), stores=stores or sources(plan),
    )
    assert count == len(plan.mappings)
    return root, digest


def mounted(plan, root, digest, *, missing=()):
    pubs = {p.identity.dataset: p for p in (plan.base, *plan.mods) if p.identity.dataset not in missing}
    apps = {}
    for key in pubs:
        app = FastAPI()
        app.state.dataset_id = key
        names = {"sword": "同名", "other": "其他"} if key == "eldenring" else {
            "blade": "剑", "split": "另一把", "hidden": "隐藏", "other": "其他",
        }
        app.state.catalog_service = SimpleNamespace(article_names=names, article_names_en={"blade": "Blade"})
        app.state.detail_enabled = True
        install_comparison_route(app)
        apps[key] = app
    main = apps.pop("eldenring")
    main.state.dataset_publications, main.state.dataset_apps = pubs, apps
    for key, child in apps.items():
        main.mount("/datasets/" + key, child)
    choices = [{"id": key, "capabilities": {}} for key in pubs]
    install_comparisons(main, choices, root, digest)
    return main, choices


def test_bidirectional_api_omits_private_evidence_and_unreachable_links(tmp_path):
    plan = review()
    app, choices = mounted(plan, *package(tmp_path, plan))
    assert all(item["capabilities"]["dataset_comparison"] for item in choices)
    path = "/v1/dataset-comparisons"
    with closing(app.state.comparison_store), TestClient(app) as client:
        result = client.get(path, params={"entity_id": "sword"})
        assert result.status_code == 200
        assert not any(key in result.text for key in ("private", "gone", "hidden", "test-revision"))
        items = result.json()["items"]
        assert [link["target"]["entity_id"] for link in items] == ["blade", "split", None]
        assert items[0]["target"]["name_en"] == "Blade"
        assert items[0]["fields"] == [
            dict(slot=WEIGHT.model_dump(), comparison="modified", original_value=0, target_value=4,
                 original_state="known", target_state="known")
        ]
        assert {f["comparison"] for f in items[1]["fields"]} == {"uncompared"}
        assert items[2]["status"] == "removed" and items[2]["fields"] == []
        assert items[2]["target"]["name"] is None
        reverse = client.get("/datasets/first" + path, params={"entity_id": "blade"}).json()
        assert reverse == dict(dataset_id="first", entity_id="blade", items=items[:1])
        assert client.get(path, params={"entity_id": "other"}).json()["items"] == []
        assert client.get(path, params={"entity_id": "invalid"}).status_code == 404
        assert client.get(path, params={"entity_id": " "}).status_code == 422
        assert client.get("/datasets/second" + path, params={"entity_id": "gone"}).status_code == 404
        del app.state.dataset_apps["first"].state.catalog_service.article_names["blade"]
        assert client.get(path, params={"entity_id": "sword"}).json()["items"] == items[1:]
        app.state.dataset_apps["second"].state.catalog_service.article_names["gone"] = "still here"
        assert client.get(path, params={"entity_id": "sword"}).json()["items"] == items[1:2]


@pytest.mark.parametrize("reason", ["off", "wrong_pin", "changed", "bad_base", "no_mods"])
def test_optional_comparisons_fail_closed_without_breaking_other_routes(tmp_path, reason):
    plan = review()
    root, digest = package(tmp_path, plan)
    if reason == "off":
        root = None
    if reason == "wrong_pin":
        digest = "0" * 64
    if reason == "changed":
        with (root / "comparisons.sqlite3").open("ab") as f:
            f.write(b"changed")
    if reason == "bad_base":
        plan = plan.model_copy(update={"base": plan.base.model_copy(update={"detail_sha256": "9"*64})})
    missing = ("first", "second") if reason == "no_mods" else ()
    app, choices = mounted(plan, root, digest, missing=missing)
    assert not any(c["capabilities"].get("dataset_comparison") for c in choices)
    with TestClient(app) as client:
        assert client.get("/v1/dataset-comparisons?entity_id=sword").status_code == 503


def test_withdrawn_mod_is_skipped_and_active_side_still_works(tmp_path):
    plan = review()
    root, digest = package(tmp_path, plan)
    app, _ = mounted(plan, root, digest, missing=("first",))
    with closing(app.state.comparison_store), TestClient(app) as client:
        items = client.get("/v1/dataset-comparisons?entity_id=sword").json()["items"]
        assert [x["status"] for x in items] == ["removed"]
        assert client.get("/datasets/first/v1/dataset-comparisons?entity_id=blade").status_code == 404


@pytest.mark.parametrize("changes", [
    {"unit": "kg"}, {"route": "shop"}, {"level": 1}, {"affinity": "heavy"},
    {"context": "pvp"}, {"form": "other"}, {"field": "arbitrary"},
])
def test_review_requires_an_allowed_complete_slot(changes):
    payload = review().model_dump()
    payload["slots"][0].update(changes)
    with pytest.raises(ValueError):
        ComparisonReview.model_validate(payload)


def test_build_rejects_stale_approval_and_duplicate_identity_decisions(tmp_path):
    plan = review()
    raw = plan.model_dump()
    raw["mappings"] += raw["mappings"][:1]
    with pytest.raises(ValueError, match="duplicate"):
        ComparisonReview.model_validate(raw)
    source = tmp_path / "review.json"
    source.write_text(plan.model_dump_json(), encoding="utf-8")
    with pytest.raises(ValueError, match="approval"):
        build_comparisons(source, tmp_path / "new", approved_review="a"*64, stores=sources(plan))
    assert not (tmp_path / "new").exists()


def test_review_rejects_mixed_tombstones_unmapped_facts_and_wrong_baseline():
    for case in ("tombstone", "address", "baseline", "private", "nan"):
        raw = json.loads(review().model_dump_json())
        if case == "tombstone":
            raw["mappings"][0]["status"] = "removed"
        if case == "address":
            raw["facts"][0]["address"]["entity"] = "unmapped"
        if case == "baseline":
            raw["mods"][0]["baseline"] = None
        if case == "private":
            raw["mappings"][0]["proof"]["reviewed"] = False
        if case == "nan":
            raw["facts"][0]["value"] = float("inf")
        with pytest.raises(ValueError):
            ComparisonReview.model_validate(raw)


@pytest.mark.parametrize("reason", ["present", "unreachable_original", "unreachable_target", "unbound"])
def test_package_requires_the_exact_reviewed_publications_and_real_endpoints(tmp_path, reason):
    plan = review()
    stores = sources(plan)
    if reason == "present":
        stores["second"] = Snapshot(plan.mods[1], frozenset(), frozenset({"gone"}), {})
    elif reason == "unreachable_original":
        stores["eldenring"] = Snapshot(plan.base, frozenset(), frozenset({"sword"}), {})
    elif reason == "unreachable_target":
        stores["first"] = Snapshot(plan.mods[0], frozenset(), frozenset({"blade"}), {})
    else:
        del stores["first"]
    with pytest.raises(ValueError, match="tombstone|unreachable|unbound"):
        package(tmp_path, plan, stores)
    assert not (tmp_path / "package").exists()


@pytest.mark.parametrize("change", ["duplicate", "coerced", "placeholder", "foreign"])
def test_review_bytes_are_unambiguous_and_licensed(tmp_path, change):
    plan = review()
    data = plan.model_dump(mode="json")
    if change == "coerced":
        data["mappings"][0]["proof"]["reviewed"] = "true"
    if change == "placeholder":
        data["facts"][0]["evidence"]["license"] = "Pending"
    if change == "foreign":
        data["facts"][0]["evidence"]["owner"] = data["mods"][0]["identity"]
    raw = json.dumps(data)
    if change == "duplicate":
        raw = '{"facts":[],' + raw[1:]
    source = tmp_path / "review.json"
    source.write_bytes(raw.encode())
    with pytest.raises(ValueError) as exc:
        build_comparisons(source, tmp_path / "package", approved_review=sha256(raw.encode()).hexdigest(),
                          stores=sources(plan))
    assert "private-table" not in str(exc.value)
    assert not (tmp_path / "package").exists()


def test_legacy_hints_never_become_approved_links_or_tombstones():
    plan = review()
    stores = sources(plan)
    stores["eldenring"].hints["sword"] = dict(peer="first", entity="blade", visibility="local_only")
    stores["first"].hints.update({
        "blade": dict(peer="eldenring", entity="sword", status="removed", visibility="local_only"),
        "split": dict(peer="other", entity="sword", status="matched", visibility="local_only"),
    })
    report = inventory(stores)
    assert report["purpose"] == "private-review-only"
    first = report["summary"]["first"]
    assert first["candidate"] == first["unknown"] == first["uncompared"] == 1
    assert first["both_in_catalog"] == first["reciprocal"] == 1
    assert {row["status"] for row in report["rows"]} == {"candidate", "unknown", "uncompared"}
    with pytest.raises(ValueError):
        ComparisonReview.model_validate(report)
