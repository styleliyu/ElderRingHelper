"""Rebind an audited M1/M2 guide index when only unillustrated entries were added.

Inspect the previous collection and its index with --inspect. Pin the returned
index SHA-256 when writing a new private copy. No encoder or model is used.
"""
from __future__ import annotations

import argparse
from collections.abc import Iterable
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from elden_rag.evaluation.build.package import require_private_output
from elden_rag.storage.visual_store import IconManifest, VisualManifest

if __package__:
    from . import build_mod_visuals as visuals
else:
    import build_mod_visuals as visuals


_FILES = {
    "m1": ("visual-manifest.json", "entries.json", "vectors.npy"),
    "m2": ("icon-manifest.json", "vectors.npy", "gallery.npy"),
}


def _require(condition: object, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def _root(path: Path) -> Path:
    _require(not path.is_symlink() and not path.drive.startswith("\\\\"), "expected a local directory")
    path = path.resolve(strict=True)
    _require(path.is_dir() and not path.drive.startswith("\\\\"), "invalid local directory")
    return path


def _json(path: Path) -> dict:
    return json.loads(path.read_bytes(), object_pairs_hook=visuals._unique)


def _only(folder: Path, names: Iterable[str]) -> None:
    _require({p.name for p in folder.iterdir()} == set(names), "unlisted or missing files in " + folder.name)


def _index_files(index: Path, dataset: str) -> dict[str, str]:
    _only(index, _FILES)
    files = {}
    for mode, expected in _FILES.items():
        _only(visuals._inside(index, mode), [dataset])
        base = visuals._inside(index, f"{mode}/{dataset}")
        _only(base, expected)
        for name in expected:
            file = visuals._inside(base, name)
            _require(file.is_file(), "expected regular visual files")
            files[f"{mode}/{dataset}/{name}"] = visuals._digest(file)
    return files


def _fingerprint(files: dict[str, str]) -> str:
    return sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _bindings(root: Path) -> dict[Path, tuple]:
    """Guard the already verified package while copying, without rebuilding its source joins."""
    paths = [root / "registration.json", root / "mod-items.json", root / "images/manifest.json"]
    paths.extend(visuals._inside(root, "source").iterdir())
    paths.extend(visuals._inside(root, "package").rglob("*"))
    state = {}
    for path in paths:
        path = visuals._inside(root, path.relative_to(root).as_posix())
        if path.is_dir():
            continue
        _require(path.is_file(), "expected regular collection files")
        stat = path.stat()
        digest = visuals._digest(path) if path.suffix in {".json", ".jsonl"} else None
        state[path] = stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, digest
    return state


@dataclass(frozen=True)
class _Images:
    version: str
    entries: tuple
    files: dict[str, str]
    attribution: dict[str, str]
    cards: frozenset[str]


def _images(root: Path, source: visuals.Collection) -> _Images:
    """Compare both WebPs for every entity, independent of the truncated release identifier."""
    images = source.images
    data = _json(visuals._inside(root, "images/manifest.json"))
    _require(set(data) == {"schema_version", "asset_version", "rag_build_id", "detail_build_ids", "entries"}
             and data["rag_build_id"] == source.build.rag_build_id
             and data["detail_build_ids"] == [source.build.detail_build_id]
             and data["asset_version"] == images.version and images.version
             and not source.build.mapping_manifest_sha256 and not images.mapped_images,
             "expected an independent, version-bound guide image manifest")
    entries = data["entries"]
    _require(tuple(entries) == tuple(row.entity_id for row in source.entries), "changed image entry order")
    assets = visuals._inside(root, "images/" + images.version)
    _only(assets, ("detail", "thumb"))
    files = {}
    for kind in ("detail", "thumb"):
        folder = visuals._inside(assets, kind)
        _only(folder, (key.split("/", 1)[1] for key in images.files if key.startswith(kind + "/")))
    for i, row in enumerate(source.entries, 1):
        entry = entries[row.entity_id]
        for kind, field in (("detail", "detail"), ("thumb", "thumbnail")):
            relative = f"{kind}/{i:05d}.webp"
            path = visuals._inside(assets, relative)
            _require(images.files.get(relative) == path
                     and entry[field]["url"] == f"/media/entry-images/{images.version}/{relative}",
                     "unexpected guide image mapping")
            files[relative] = visuals._digest(path)
            if field == "detail":
                _require(files[relative] == row.asset_sha256, "guide image changed during verification")
    records = _json(visuals._inside(root, "mod-items.json"))["items"]
    attribution = {key: records[key]["image_url"] for key in entries}
    return _Images(images.version, tuple(entries.items()), files, attribution, frozenset(records))


def _verify(index: Path, source: visuals.Collection) -> tuple[VisualManifest, IconManifest]:
    dataset = source.build.dataset_id
    m1 = index / "m1" / dataset
    m2 = index / "m2" / dataset
    visual = VisualManifest.model_validate(_json(m1 / "visual-manifest.json"))
    icon = IconManifest.model_validate(_json(m2 / "icon-manifest.json"))
    _require(visual.model == icon.model == visuals.MODEL and visual.revision == icon.revision == visuals.REVISION
             and visual.encoder_sha256 == visuals.TEXT_SHA and visual.tokenizer_sha256 == visuals.TOKENS_SHA
             and visual.threshold == 0.09476231038570405 and visual.strong_threshold == 0.12640988551679877
             and icon.threshold == 0.98, "incompatible guide model or calibration")
    expected = json.dumps([entry.model_dump() for entry in source.entries], ensure_ascii=False, sort_keys=True).encode()
    _require((m1 / "entries.json").read_bytes() == expected, "changed visual entry metadata or row order")
    visuals._verify(index, source)
    return visual, icon


def _previous(previous: Path, index: Path, pin: str | None):
    before = visuals.read_collection(previous)
    files = _index_files(index, before.build.dataset_id)
    if pin is not None:
        _require(pin == _fingerprint(files), "previous visual index does not match the pinned digest")
    visual, icon = _verify(index, before)
    return before, _images(previous, before), files, visual, icon


def inspect(previous: Path, index: Path) -> dict:
    previous, index = _root(previous), _root(index)
    before, images, files, _, _ = _previous(previous, index, None)
    _require(files == _index_files(index, before.build.dataset_id), "visual index changed while inspecting")
    return dict(dataset=before.build.dataset_id, entries=len(before.entries), icons=len(before.assets),
                image_files=len(images.files), index_sha256=_fingerprint(files))


def reuse(*, previous: Path, collection: Path, index: Path, output: Path, index_sha256: str) -> dict:
    previous, collection, index = map(_root, (previous, collection, index))
    require_private_output(output)
    dest = output.resolve()
    _require(not output.is_symlink() and not dest.drive.startswith("\\\\") and previous != collection
             and all(not dest.is_relative_to(root) for root in (previous, collection, index)),
             "keep the new visual index separate from all inputs")
    _require(isinstance(index_sha256, str) and len(index_sha256) == 64, "pin the previous visual index")
    bindings = _bindings(previous), _bindings(collection)
    old, before, files, visual, icon = _previous(previous, index, index_sha256)
    current = visuals.read_collection(collection)
    dataset = old.build.dataset_id
    _require(current.build.dataset_id == dataset and current.build != old.build
             and current.entries == old.entries and tuple(current.assets) == tuple(old.assets),
             "different guide, unchanged build, or changed visual entry bindings")
    after = _images(collection, current)
    _require(before.cards <= after.cards and before.version == after.version and before.files == after.files
             and before.entries == after.entries and before.attribution == after.attribution,
             "missing cards or changed guide image files, attribution or metadata")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent, prefix=".reuse-guide-visuals-") as scratch:
        stage = Path(scratch) / "indexes"
        for mode, manifest in (("m1", visual), ("m2", icon)):
            folder = stage / mode / dataset
            folder.mkdir(parents=True)
            name, *payloads = _FILES[mode]
            for payload in payloads:
                rel = f"{mode}/{dataset}/{payload}"
                shutil.copyfile(visuals._inside(index, rel), folder / payload)
                _require(visuals._digest(folder / payload) == files[rel], "changed visual payload during copy")
            bound = manifest.model_copy(update={"build": current.build})
            (folder / name).write_text(bound.model_dump_json(indent=2), encoding="utf8")
        _verify(stage, current)
        _require(after == _images(collection, current) and before == _images(previous, old)
                 and bindings == (_bindings(previous), _bindings(collection)),
                 "guide changed during visual migration")
        _require(files == _index_files(index, dataset), "previous visual index changed during migration")
        fingerprint = _fingerprint(_index_files(stage, dataset))
        require_private_output(dest)
        stage.rename(dest)
    return dict(dataset=dataset, entries=len(current.entries), icons=len(current.assets),
                added_cards=len(after.cards - before.cards), encoded_icons=0,
                build=current.build.model_dump(), index_sha256=fingerprint)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("previous", "index", "collection", "output"):
        parser.add_argument("--" + name, type=Path, required=name in ("previous", "index"))
    parser.add_argument("--inspect", action="store_true", help="Verify the existing pair and print its SHA-256")
    parser.add_argument("--index-sha256")
    args = parser.parse_args()
    new_args = (args.collection, args.output, args.index_sha256)
    if args.inspect and any(new_args):
        parser.error("--inspect accepts only --previous and --index")
    if not args.inspect and not all(new_args):
        parser.error("supply --collection, --output and --index-sha256 from the reviewed previous index")
    try:
        result = inspect(args.previous, args.index) if args.inspect else reuse(
            previous=args.previous, collection=args.collection, index=args.index,
            output=args.output, index_sha256=args.index_sha256,
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
