"""Offline checks for the assembled local atlas, independent of its runtime registry.

An atlas-review-v1 file is a private operator input. Pin the serving tree, game
data, image directory and runtime manifest by absolute path. For every guide
supply a GuideBinding, collection directory, approved mod-items digest and rights
review. Illustrated collections also require approval of reviewed-icons.jsonl
and its originals. Every image approval covers the published files (image_digest).
Never infer an approval from a mounted dataset or a URL.
"""
from __future__ import annotations

from contextlib import closing
from hashlib import file_digest, sha256
import json
from pathlib import Path, PureWindowsPath
import sqlite3
from typing import TYPE_CHECKING, Any, Literal

from pydantic import model_validator

from elden_rag.domain.dataset import Digest, Publication
from elden_rag.domain.p0 import StrictModel
from elden_rag.evaluation.guide_release import GuideBinding
from elden_rag.ingest.mod_guide import Slug, Text
from elden_rag.ingest.review_input import parse_review, placeholder

if TYPE_CHECKING:
    from elden_rag.storage.entry_images import EntryImageStore


# Release, articles and illustrated articles. The overlay baseline is not selectable.
CURRENT_ATLAS = {
    "eldenring": ("1.17.1", 3961, 2996),
    "convergence": ("convergence-3.0.2.0/regulation-11711000", 5772, 4149),
    "the-hollow-throne": ("tht-1.17.1-2026.09.28/regulation-11711000", 4301, 3033),
    "reforged-guide": ("guide-2026-12-26.5", 2233, 610),
    "graceborne-guide": ("alpha-guide-2026-12-26.5", 253, 0),
    "clever-guide": ("26.2-guide-2026-12-26.8", 115, 47),
    "onimusha-guide": ("10-guide-2026-12-26.5", 345, 233),
    "golden-age-guide": ("guide-2026-12-26.3", 324, 0),
    "erte-guide": ("erte-notes-2026-12-26.4", 126, 0),
    "age-of-night-guide": ("1.5.0-guide-2026-12-26.4", 178, 32),
}


class Approval(StrictModel):
    license: Text
    reviewed: bool
    uses: tuple[Literal["local", "display"], ...]

    @model_validator(mode="after")
    def require_display(self) -> Approval:
        if (not self.reviewed or self.license.strip() != self.license or placeholder(self.license)
                or len(self.uses) != 2 or set(self.uses) != {"local", "display"}):
            raise ValueError("missing local and display approval")
        return self


class ImageApproval(Approval):
    rendered_sha256: Digest


class IconApproval(ImageApproval):
    directory: Path
    review_sha256: Digest


class CollectionPin(GuideBinding):
    directory: Path
    mod_items_sha256: Digest
    approval: Approval
    icons: IconApproval | None


class AtlasReview(StrictModel):
    format: Literal["atlas-review-v1"]
    tree: Path
    game_data: Path
    game_images: Path
    game_approvals: dict[str, ImageApproval]
    runtime_manifest: Path
    guides: tuple[CollectionPin, ...]

    @model_validator(mode="after")
    def check_inventory(self) -> AtlasReview:
        required = {name for name in CURRENT_ATLAS if name.endswith("-guide")}
        if set(self.game_approvals) != CURRENT_ATLAS.keys() - required:
            raise ValueError("missing or unexpected game image approval")
        names = {guide.publication.identity.dataset for guide in self.guides}
        if names != required or len(self.guides) != len(names):
            raise ValueError("missing or duplicate atlas guide")
        for guide in self.guides:
            owner = guide.publication.identity
            version, total, illustrated = CURRENT_ATLAS[owner.dataset]
            if ((owner.release, guide.total) != (version, total) or bool(guide.icons) != bool(illustrated)
                    or guide.directory.name != owner.dataset):
                raise ValueError("wrong guide release or missing icon approval")
        return self

    def asset_roots(self) -> tuple[Path, ...]:
        return (self.tree, self.game_data, self.game_images, *(pin.directory for pin in self.guides),
                *(pin.icons.directory for pin in self.guides if pin.icons))

    def extend(self, spec: dict[str, Any]) -> None:
        games = {key for key in CURRENT_ATLAS if not key.endswith("-guide")}
        if set(spec) != games | {"baseline"} or any(spec[key]["total"] != CURRENT_ATLAS[key][1] for key in games):
            raise ValueError("unexpected atlas game inventory")
        for guide in self.guides:
            spec[guide.publication.identity.dataset] = {**guide.expectation(), "collection": guide}


class ReviewedIcon(StrictModel):
    slug: Slug
    image: str
    image_url: str
    sha256: Digest


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate atlas key")
    return result


def read_object(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_bytes(), object_pairs_hook=_unique)
    if not isinstance(data, dict):
        raise ValueError("invalid atlas object")
    return data


def regular(path: Path, *, directory: bool = False) -> Path:
    if (not path.is_absolute() or path.drive.startswith("\\\\") or ".." in path.parts or path.is_symlink()
            or path.resolve(strict=True) != path or not (path.is_dir() if directory else path.is_file())):
        raise ValueError("missing or linked atlas input")
    return path


def load_review(path: Path) -> AtlasReview:
    review = parse_review(regular(path.absolute()).read_bytes(), AtlasReview, "atlas review")
    for root in review.asset_roots():
        regular(root, directory=True)
        if path.resolve().is_relative_to(root):
            raise ValueError("keep the atlas review outside the selected assets")
    regular(review.runtime_manifest)
    return review


def _match(parent: Path, row: dict, field: str, expected: Path, *, directory: bool = False) -> None:
    value = row.get(field)
    if (not isinstance(value, str) or not value or ".." in PureWindowsPath(value).parts
            or parent / value != expected):
        raise ValueError(f"atlas path mismatch for {field}")
    regular(expected, directory=directory)


def check_game_identity(name: str, raw: dict, version: str | None = None) -> None:
    publication = Publication.model_validate(raw)
    release = CURRENT_ATLAS[name][0]
    if (publication.identity.dataset != name or publication.identity.release != release
            or version not in (None, release)):
        raise ValueError("wrong game release")
    if name == "the-hollow-throne":
        base = publication.baseline
        if (not base or base.dataset != "eldenring" or base.release != CURRENT_ATLAS["eldenring"][0]
                or publication.scope != "overlay"):
            raise ValueError("wrong overlay baseline")
    elif publication.baseline is not None or publication.scope == "overlay":
        raise ValueError("unexpected overlay")


def check_game_layer(directory: Path, expected: list, baseline: Path | None) -> None:
    pointer = read_object(regular(directory / "current-manifest.json"))
    build, digest = expected
    if (pointer.get("active_build_id") != build or pointer.get("database_sha256") != digest
            or pointer.get("database_path") != f"{build}/knowledge.sqlite3"):
        raise ValueError("game layer binding mismatch")
    regular(directory / build / "knowledge.sqlite3")
    if baseline is None:
        if "overlay_base" in pointer:
            raise ValueError("unexpected game overlay")
        return
    overlay = pointer["overlay_base"]
    manifest = baseline.parents[2] / "baseline-manifest.json"
    for field, target in (("database_path", baseline), ("baseline_manifest_path", manifest)):
        value = overlay[field]
        if (not isinstance(value, str) or PureWindowsPath(value).anchor
                or (directory / value).resolve(strict=True) != regular(target)):
            raise ValueError("overlay outside pinned baseline")


def image_digest(store: EntryImageStore) -> str:
    """Fingerprint the reviewed renditions directly, independent of the encoder version."""
    if not store.root or not store.version or not store.manifest_sha256 or not store.files:
        raise ValueError("missing image release")
    digest = sha256()
    for value in (store.dataset_id, CURRENT_ATLAS[store.dataset_id][0], store.manifest_sha256, store.mapping_sha256):
        digest.update((value or "").encode() + b"\0")
    for relative, path in sorted(store.files.items()):
        if path != store.root / store.version / relative:
            raise ValueError("redirected release image")
        digest.update(relative.encode() + b"\0" + bytes.fromhex(_digest(path)))
    return digest.hexdigest()


def check_game_images(root: Path, spec: dict[str, Any]) -> dict[str, str]:
    """Open the two permission mappings with the exact original store used by the service."""
    from elden_rag.storage.entry_images import EntryImageStore

    stores = {}
    for name in CURRENT_ATLAS:
        if name.endswith("-guide"):
            continue
        release = spec[name]
        directory = regular(root / name, directory=True)
        regular(directory / "manifest.json")
        original = name == "eldenring"
        store = EntryImageStore(
            directory, dataset_id=name, rag_build_id=release["rag"][0],
            api_prefix="" if original else f"/datasets/{name}",
            mapping_manifest_path=None if original else regular(root / f"{name}.json"),
            source_stores=None if original else {"eldenring": stores["eldenring"]},
        )
        detail = release["detail"][0]
        if detail not in store.native_build_ids or not store.images:
            raise ValueError("missing native game image binding")
        if not original and (detail not in store.mapping_build_ids
                             or store.mapping_sha256 != release["aliases_sha256"]
                             or not store.mapping_meta
                             or store.mapping_meta["target_release"] != CURRENT_ATLAS[name][0]):
            raise ValueError("game image permission binding mismatch")
        stores[name] = store
    return {name: image_digest(store) for name, store in stores.items()}


def check_paths(parent: Path, row: dict, spec: dict, review: AtlasReview) -> None:
    name = row["id"]
    pin = spec.get("collection")
    package = pin.directory / "package" if pin else review.tree / name
    project = Path(__file__).resolve().parents[3]
    _match(parent, row, "project_root", project, directory=True)
    _match(parent, row, "config_path", project / "config/rag/local-full.toml")
    _match(parent, row, "hybrid_config_path", project / "config/rag/hybrid-serving.toml")
    feedback = parent / "feedback" / name
    if (parent / row["feedback_root"] != feedback or feedback.resolve() != feedback
            or any(feedback.is_relative_to(root) or root.is_relative_to(feedback) for root in review.asset_roots())):
        raise ValueError("invalid feedback directory")
    for layer in ("rag", "detail"):
        _match(parent, row, layer + "_root", package / layer, directory=True)
    _match(parent, row, "runtime_manifest_path", review.runtime_manifest)
    _match(parent, row, "vector_manifest_path", package / "rag" / spec["rag"][0] / "hybrid/vector-manifest.json")
    if pin:
        # Staged registrations omit paths. Compare their portable fields only.
        original = read_object(regular(pin.directory / "registration.json"))
        fields = ("id", "label", "version", "publication", "rag_build_id", "detail_build_id", "mod_items_sha256")
        if any(original.get(key) != row.get(key) for key in fields) or original.get("require_hybrid", True) is not True:
            raise ValueError("assembled guide differs from selected registration")
        _match(parent, row, "data_root", package, directory=True)
        _match(parent, row, "mod_items_manifest", pin.directory / "mod-items.json")
        if row.get("mod_items_sha256") != pin.mod_items_sha256 or row.get("image_mapping_manifest") is not None:
            raise ValueError("wrong item digest or cross-dataset mapping")
        if pin.icons:
            _match(parent, row, "images_root", pin.directory / "images", directory=True)
        elif row.get("images_root") is not None:
            raise ValueError("undeclared collection images")
    else:
        if "mod_items_manifest" in row or "mod_items_sha256" in row:
            raise ValueError("unexpected game collection")
        _match(parent, row, "data_root", review.game_data, directory=True)
        _match(parent, row, "images_root", review.game_images / name, directory=True)
        _match(parent, row, "image_mapping_manifest", review.game_images / f"{name}.json")


def _digest(path: Path) -> str:
    with regular(path).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def read_icon_reviews(directory: Path, review_sha256: str) -> dict[str, str]:
    root = regular(directory, directory=True)
    raw = regular(root / "reviewed-icons.jsonl").read_bytes()
    if sha256(raw).hexdigest() != review_sha256:
        raise ValueError("icon review changed")
    approved = {}
    for line in raw.splitlines():
        icon = parse_review(line, ReviewedIcon, "reviewed icon")
        relative = PureWindowsPath(icon.image)
        if (icon.slug in approved or relative.anchor or ".." in relative.parts
                or _digest(root / icon.image) != icon.sha256):
            raise ValueError("duplicate, changed or uncontained reviewed icon")
        approved[icon.slug] = icon.image_url
    return approved


def _images(pin: GuideBinding, root: Path, illustrated: bool) -> EntryImageStore | None:
    from elden_rag.storage.entry_images import EntryImageStore

    name = pin.publication.identity.dataset
    if not illustrated:
        if root.exists() or root.is_symlink():
            raise ValueError("unexpected images for unillustrated collection")
        return None
    regular(root, directory=True)
    files = set()
    for child in root.rglob("*"):
        regular(child, directory=child.is_dir())
        if child.is_file():
            files.add(child)
    manifest = read_object(root / "manifest.json")
    if manifest.get("detail_build_ids") != [pin.detail_build_id]:
        raise ValueError("unexpected image build")
    images = EntryImageStore(root, dataset_id=name, api_prefix=f"/datasets/{name}", rag_build_id=pin.rag_build_id)
    if len(images.files) != 2 * len(images.images) or files != {root / "manifest.json", *images.files.values()}:
        raise ValueError("unlisted or shared guide image files")
    return images


def check_collection(pin: CollectionPin) -> dict[str, int]:
    approved = read_icon_reviews(pin.icons.directory, pin.icons.review_sha256) if pin.icons else {}
    return check_collection_files(pin, pin.directory, pin.mod_items_sha256, approved,
                                  pin.icons.rendered_sha256 if pin.icons else None)


def check_collection_files(
    pin: GuideBinding, directory: Path, mod_items_sha256: str, approved: dict[str, str],
    rendered_sha256: str | None,
) -> dict[str, int]:
    """Check content bindings only. The separate operator approval is required for release."""
    from elden_rag.application.catalog import CatalogService
    from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
    from elden_rag.storage.mod_items import check_mod_sources, read_mod_items

    owner = pin.publication.identity
    name = owner.dataset
    package = directory / "package"
    expected = pin.expectation()
    for layer in ("rag", "detail"):
        build, digest = expected[layer]
        db = package / layer / build / "knowledge.sqlite3"
        if _digest(db) != digest:
            raise ValueError("guide database digest mismatch")
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
            row, = conn.execute("SELECT manifest_json FROM build_manifest")
            meta = json.loads(row[0], object_pairs_hook=_unique)
            if (meta.get("dataset_id"), meta.get("release_version")) != (name, owner.release):
                raise ValueError("guide database owner or edition mismatch")
    with ReadOnlyRepository.open_current(package / "rag") as rag:
        if not rag.is_mod_guide or rag.has_foreign_chunk_sources(name):
            raise ValueError("foreign guide sources")
    images = _images(pin, directory / "images", bool(approved))
    if (image_digest(images) if images else None) != rendered_sha256:
        raise ValueError("image approval does not match the released files")
    with DetailReadOnlyRepository.open_current(package / "detail") as detail, closing(
        CatalogService(detail, use_prepared=True)
    ) as catalog:
        items = read_mod_items(
            regular(directory / "mod-items.json"), digest=mod_items_sha256,
            dataset=name, edition=owner.release, rag_build=pin.rag_build_id, detail_build=pin.detail_build_id,
            article_ids=catalog.article_names, images=images,
        )
        if (not catalog.prepared or len(items) != pin.total or items.keys() != catalog.article_names.keys()
                or catalog.article_names.get(pin.entity_id) != pin.query):
            raise ValueError("incomplete guide catalog")
        check_mod_sources(items, owner, detail)
    illustrated = {eid: item.image_url for eid, item in items.items() if item.image_url}
    if (len(illustrated) != CURRENT_ATLAS[name][2] or len(approved) != len(illustrated)
            or any(approved.get(eid.split(":")[2].removeprefix(name + "-")) != url
                   for eid, url in illustrated.items())):
        raise ValueError("missing or mismatched icon review")
    return {"items": len(items), "illustrated": len(illustrated)}
