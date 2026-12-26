"""Synthetic prepared packs, including a staged variant without source JSONL."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

import pytest

from scripts import compare_atlas_inventory as tool

pytestmark = pytest.mark.synthetic_contract


def _write(path: Path, data: dict | list) -> str:
    if isinstance(data, list):
        text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in data)
    else:
        text = json.dumps(data, ensure_ascii=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = text.encode()
    path.write_bytes(raw)
    return sha256(raw).hexdigest()


def _read(path: Path) -> dict:
    return json.loads(path.read_bytes())


def _pack(root: Path, *, new=False, key="demo-guide", staged=False, pictured=True) -> Path:
    version = "v2" if new else "v1"
    rag, detail = "p1-" + "a" * 16, "p5-" + "b" * 16
    asset = "ei-" + ("2" if new else "1") * 16
    extra = "added" if new else "removed"
    records, icons, entries, reviews = {}, {}, [], []
    source = dict(url="https://sources.example/a", revision="1", locator="private locator")
    fact = dict(label_zh="属性", label_en="Trait", value_zh="属性值", value_en="Private trait")
    for i, slug in enumerate(("alpha", "beta", "gamma", extra, "entry-only"), 1):
        eid = f"er:item:{key}-{slug}"
        card = dict(summary_zh="私有描述", summary_en="Private contents",
                    facts=[fact], sources=[source], image_url=None, acquisition_types=[])
        if slug == "alpha":
            card["acquisition_types"] = ["pickup"]
            if new:
                card["facts"].append(dict(fact, value_en="Private revised trait"))
                card["sources"].append(dict(source, locator="second private locator"))
        if new:
            card["acquisition_evidence"] = [
                dict(method=method, evidence_zh="私有描述", evidence_en="Private contents")
                for method in card["acquisition_types"]
            ]
        renamed = new and slug == "gamma"
        entries.append(dict(slug=slug, kind="item", zh=("新版" if renamed else "测试") + slug,
                            en="Item " + slug, aliases=["测试" + slug] if renamed else [],
                            summary_zh=card["summary_zh"], summary_en=card["summary_en"], sources=card["sources"]))
        if slug == "entry-only":
            continue
        records[eid] = card
        if not pictured or (new and slug == "beta"):
            continue
        card["image_url"] = f"https://images.example/{slug}" + ("2" if new and slug == "gamma" else "")
        digest = "f" * 64 if new and slug == "alpha" else "a" * 64
        reviews.append(dict(slug=slug, sha256=digest, image_url=card["image_url"], image="private.png"))
        prefix = f"/media/entry-images/{asset}/"
        icons[eid] = {size: dict(width=2, height=2, url=f"{prefix}{folder}/{i:05}.webp")
                      for size, folder in (("thumbnail", "thumb"), ("detail", "detail"))}
    if not staged:
        links = [dict(kind="related", from_slug="alpha", to_slug=target, reviewed=True,
                      evidence_slug="alpha", evidence_zh="私有", evidence_en="Private",
                      qualifier_zh="旧" if target != "gamma" or not new else "新",
                      qualifier_en="Old" if target != "gamma" or not new else "New")
                 for target in ("beta", "gamma", extra)]
        _write(root / "source/manifest.json", dict(
            format="mod-guide-v1", purpose="evaluation", dataset=key, edition=version,
            captured_at="2026-12-26", label="人工资料", label_en="Synthetic guide", reviewed=True,
            source_hosts=["sources.example"], license="test", uses=["local", "display"],
            entries_sha256=_write(root / "source/entries.jsonl", entries),
            links_sha256=_write(root / "source/links.jsonl", links)))
    images = _write(root / "images/manifest.json", dict(
        schema_version=1, asset_version=asset, rag_build_id=rag, detail_build_ids=[detail],
        entries=icons)) if icons else None
    digest = _write(root / "mod-items.json", dict(
        format="mod-items-v1", dataset=key, edition=version, rag_build_id=rag,
        detail_build_id=detail, items=records, images_sha256=images))
    _write(root / "registration.json", dict(
        id=key, version=version, rag_build_id=rag, detail_build_id=detail, mod_items_sha256=digest,
        mod_items_manifest="private-path/missing.json", images_root="private-path/images",
        publication=dict(identity=dict(dataset=key, release=version, game="eldenring"))))
    _write(root / "reviewed-icons.jsonl", reviews)
    return root


def _cli(capsys, *args) -> dict:
    code = tool.main(["--json", *map(str, args)])
    out = capsys.readouterr()
    assert not out.err
    report = json.loads(out.out)
    content = json.dumps(report, ensure_ascii=False).lower()
    for private in ("private", "私有", ".example", "https", "jsonl", ".png", ".webp", "a" * 64):
        assert private not in content
    assert code == (0 if report["status"] == "ok" else 2)
    return report


def test_comparison_tracks_source_sha_separately_from_webp_release_and_attribution(tmp_path, capsys):
    a, b = _pack(tmp_path / "a"), _pack(tmp_path / "b", new=True)
    report = _cli(capsys, a, b, "--before-icons", a / "reviewed-icons.jsonl",
                  "--after-icons", b / "reviewed-icons.jsonl", "--examples", 1)
    assert report["status"] == "ok"
    assert report["before"]["asset_version"] != report["after"]["asset_version"]
    changes, totals = report["changes"], report["totals"]
    assert totals["cards"] == dict(before=4, after=4, delta=0)
    assert totals["entries"] == dict(before=5, after=5, delta=0)
    assert totals["facts"] == totals["card_sources"] == dict(before=4, after=5, delta=1)
    assert totals["entry_sources"] == dict(before=5, after=6, delta=1)
    assert totals["acquisition_evidence"] == dict(before=0, after=1, delta=1)
    assert report["unsupported"] == ["before.embedded_acquisition_evidence"]
    assert report["link_kinds"] == dict(related=dict(before=3, after=3, delta=0))
    for field in ("links_added", "links_removed", "link_evidence_changed", "acquisition_evidence_changed",
                  "facts_changed", "sources_changed", "original_sha256_changed"):
        assert changes[field] == dict(count=1, examples=["er:item:demo-guide-alpha"])
    for action in ("added", "removed"):
        assert changes["cards_" + action] == dict(count=1, examples=["er:item:demo-guide-" + action])
        assert changes["entries_" + action] == changes["cards_" + action]
    assert changes["entry_names_changed"] == changes["entry_aliases_changed"] == dict(
        count=1, examples=["er:item:demo-guide-gamma"])
    assert changes["icon_attribution_changed"] == dict(count=1, examples=["er:item:demo-guide-gamma"])
    assert changes["icons_lost"] == dict(count=2, examples=["er:item:demo-guide-beta"])
    assert changes["icons_lost_on_retained_cards"] == dict(count=1, examples=["er:item:demo-guide-beta"])
    assert changes["original_sha256_unknown"]["count"] == 0


def test_unavailable_inputs_stay_unknown_and_paths_in_registration_are_ignored(tmp_path, capsys):
    a, b = _pack(tmp_path / "a"), _pack(tmp_path / "b", staged=True, new=True)
    report = _cli(capsys, a, b, "--examples", 0)
    assert report["totals"]["links"] == dict(before=3, after=None, delta=None)
    assert report["changes"]["original_sha256_changed"] is None
    assert report["changes"]["original_sha256_unknown"] == dict(count=2, examples=[])
    assert "after.guide_source" in report["unsupported"]
    assert report["link_kinds"] is None
    assert tool.main([str(a), str(b)]) == 0
    text = capsys.readouterr().out
    assert "unsupported" in text and "v1 -> v2" in text
    assert "private" not in text.lower() and str(tmp_path) not in text


def test_no_illustrations_is_a_valid_inventory(tmp_path, capsys):
    root = _pack(tmp_path, new=True, pictured=False)
    report = _cli(capsys, root, root)
    assert report["unsupported"] == []
    assert report["totals"]["illustrated"]["before"] == 0
    assert all(change["count"] == 0 for change in report["changes"].values())


@pytest.mark.parametrize("invalid", ["wrong_url", "missing", "duplicate", "bad_sha", "different_format"])
def test_explicit_review_must_match_the_version(tmp_path, capsys, invalid):
    root = _pack(tmp_path)
    path = root / "reviewed-icons.jsonl"
    rows = [json.loads(raw) for raw in path.read_bytes().splitlines()]
    if invalid == "wrong_url":
        rows[0]["image_url"] = rows[1]["image_url"]
    elif invalid == "missing":
        rows.pop()
    elif invalid == "duplicate":
        rows.append(rows[0])
    elif invalid == "bad_sha":
        rows[0]["sha256"] = "private"
    else:
        rows[0] = {"format": "unrelated-format"}
    _write(path, rows)
    report = _cli(capsys, root, root, "--before-icons", path)
    assert report["status"] == ("unsupported" if invalid == "different_format" else "error")


@pytest.mark.parametrize("invalid", ["dataset", "registration", "digest", "images", "guide", "identity",
                                     "unsafe_id", "unsafe_edition", "duplicate", "format", "missing", "examples"])
def test_unbound_private_or_unsupported_input_never_emits_card_text_or_paths(tmp_path, capsys, invalid):
    a = _pack(tmp_path / "a")
    b = _pack(tmp_path / "private", key="foreign-guide" if invalid == "dataset" else "demo-guide")
    path, cards = b / "mod-items.json", _read(b / "mod-items.json")
    registration = _read(b / "registration.json")
    if invalid == "registration":
        registration.pop("mod_items_sha256")
    elif invalid == "digest":
        registration["mod_items_sha256"] = "0" * 64
    elif invalid in {"images", "guide"}:
        filename = b / ("images/manifest.json" if invalid == "images" else "source/links.jsonl")
        filename.write_bytes(filename.read_bytes() + b"\n")
    elif invalid in {"identity", "unsafe_id", "format"}:
        if invalid == "unsafe_id":
            cards["items"]["private/text"] = cards["items"].pop(next(iter(cards["items"])))
        elif invalid == "identity":
            cards["edition"] = "v9"
        else:
            cards["format"] = "foreign"
        registration["mod_items_sha256"] = _write(path, cards)
    elif invalid == "unsafe_edition":
        registration["version"] = "private/path"
    _write(b / "registration.json", registration)
    if invalid == "duplicate":
        (b / "registration.json").write_bytes(b'{"id":"private","id":"private"}')
    if invalid == "missing":
        b = b / "absent"
    report = _cli(capsys, a, b, "--examples", 21 if invalid == "examples" else 1)
    assert report["status"] == ("unsupported" if invalid in {"format", "registration"} else "error")
