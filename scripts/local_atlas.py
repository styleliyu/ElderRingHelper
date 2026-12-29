"""Stage or serve private, relocatable atlas data. Never publishes or contacts a remote host."""
from __future__ import annotations

import argparse
from contextlib import closing
from dataclasses import dataclass, replace
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
MEDIA = ("bge", "encoder", "intent", "m1", "m2", "scaling", "images")
VISUAL_FILES = {
    "m1": ("visual-manifest.json", "entries.json", "vectors.npy"),
    "m2": ("icon-manifest.json", "gallery.npy", "vectors.npy"),
}
METADATA = ("id", "label", "version", "publication", "rag_build_id", "detail_build_id",
            "require_hybrid", "mod_items_sha256")


def _read(path: Path) -> dict:
    return json.loads(path.read_bytes())


def _write(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _digest(path: Path) -> str:
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def _checked_id(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch("[a-z][a-z0-9-]{0,47}", value):
        raise ValueError("invalid dataset name")
    return value


def _metadata(row: dict) -> dict:
    result = {key: row[key] for key in METADATA if key in row}
    key = _checked_id(result["id"])
    identity = result.get("publication", {}).get("identity")
    if identity and identity["dataset"] != key:
        raise ValueError(f"publication mismatch for {key}")
    if not re.fullmatch("p1-[a-f0-9]{16}", result["rag_build_id"]):
        raise ValueError(f"invalid catalog build for {key}")
    if not re.fullmatch("p5-[a-f0-9]{16}", result["detail_build_id"]):
        raise ValueError(f"invalid detail build for {key}")
    return result


def _additional_guide(key: str, directory: Path) -> dict:
    from elden_rag.domain.dataset import Publication
    from elden_rag.domain.guide import guide_id
    from elden_rag.domain.mod_items import ModItemManifest

    row = _metadata(_read(directory / "registration.json"))
    publication = Publication.model_validate(row.get("publication"))
    owner = publication.identity
    if (guide_id(key) != row["id"] or owner.dataset != key or owner.game != "eldenring"
            or row.get("version") != owner.release or publication.scope != "excerpt" or publication.baseline
            or not row.get("label") or set(publication.languages) != {"zh-CN", "en"}):
        raise ValueError(f"additional collection must be an independent bilingual guide: {key}")
    path = directory / "mod-items.json"
    if _digest(path) != row.get("mod_items_sha256"):
        raise ValueError(f"collection changed before registration: {key}")
    data = ModItemManifest.model_validate_json(path.read_bytes())
    if ((data.dataset, data.edition, data.rag_build_id, data.detail_build_id)
            != (key, owner.release, row["rag_build_id"], row["detail_build_id"])):
        raise ValueError(f"collection identity mismatch: {key}")
    return row


@dataclass(frozen=True)
class Atlas:
    tree: Path
    inputs: Path
    collections: dict[str, Path]
    ui: Path

    @classmethod
    def from_bundle(cls, bundle: Path, ui: Path | None = None) -> Atlas:
        meta = _read(bundle / "atlas.json")
        if meta.get("format") != "local-atlas-v1":
            raise ValueError("unsupported atlas format")
        collections = {_checked_id(key): bundle / "collections" / key for key in meta["collections"]}
        return cls(bundle / "tree", bundle / "inputs", collections, ui or bundle / "ui")

    @classmethod
    def from_roots(cls, tree: Path, inputs: Path, cards: list[Path], ui: Path | None = None) -> Atlas:
        sources: dict[str, Path] = {}
        for directory in cards:
            key = _checked_id(_read(directory / "registration.json")["id"])
            if key in sources or not key.endswith("-guide"):
                raise ValueError(f"duplicate or invalid collection {key}")
            sources[key] = directory.resolve(strict=True)
        return cls(tree.resolve(strict=True), inputs.resolve(strict=True), sources, ui or ROOT / "web/dist")

    @property
    def runtime(self) -> Path:
        return self.inputs / "bge/runtime-manifest.json"

    def registrations(self) -> dict:
        previous = _read(self.tree / "registry.json")
        result = {"schema_version": previous["schema_version"], "base": previous["base"], "datasets": []}
        seen = {"eldenring"}
        for row in previous["datasets"]:
            key = _checked_id(row["id"])
            if key in seen:
                raise ValueError(f"duplicate dataset {key}")
            seen.add(key)
            record = _metadata(row)
            if directory := self.collections.get(key):
                record = _metadata(_read(directory / "registration.json"))
                if record["id"] != key or not record.get("mod_items_sha256"):
                    raise ValueError(f"wrong guide registration for {key}")
            elif "mod_items_sha256" in record:
                raise ValueError(f"missing collection for {key}")
            result["datasets"].append(record)
        for key, directory in self.collections.items():
            if key not in seen:
                if previous["schema_version"] != 2:
                    raise ValueError("additional guides require versioned base registrations")
                result["datasets"].append(_additional_guide(key, directory))
        return result

    def registry(self, data: Path, state: Path) -> dict:
        registry = self.registrations()
        for item in registry["datasets"]:
            key = item["id"]
            assets = self.collections.get(key)
            package = assets / "package" if assets else self.tree / key
            rag = package / "rag"
            item.update(
                project_root=str(ROOT), data_root=str(package if key.endswith("-guide") else data),
                config_path=str(ROOT / "config/rag/local-full.toml"),
                hybrid_config_path=str(ROOT / "config/rag/hybrid-serving.toml"),
                feedback_root=str(state / "feedback" / key),
                runtime_manifest_path=str(self.runtime), rag_root=str(rag), detail_root=str(package / "detail"),
                vector_manifest_path=str(rag / item["rag_build_id"] / "hybrid/vector-manifest.json"),
            )
            if assets:
                item["mod_items_manifest"] = str(assets / "mod-items.json")
                if (assets / "images").is_dir():
                    item["images_root"] = str(assets / "images")
            elif not key.endswith("-guide"):
                mapping = self.inputs / "images" / f"{key}.json"
                if mapping.is_file():
                    item["image_mapping_manifest"] = str(mapping)
                item["images_root"] = str(self.inputs / "images" / key)
        return registry

    def add_visuals(self, dest: Path, packages: list[Path]) -> set[str]:
        """Add only indexed readers matching the selected collection and all its images."""
        from elden_rag.storage.entry_images import EntryImageStore
        from elden_rag.storage.visual_store import VisualStore

        added: set[str] = set()
        for index in packages:
            index = index.resolve(strict=True)
            owners = {path.name for path in (index / "m1").iterdir() if path.is_dir()}
            if not owners or owners != {path.name for path in (index / "m2").iterdir() if path.is_dir()}:
                raise ValueError("visual and icon indexes must cover the same datasets")
            for owner in sorted(owners):
                key = _checked_id(owner)
                if key not in self.collections or key in added or any((dest / mode / key).exists() for mode in VISUAL_FILES):
                    raise ValueError(f"unexpected or repeated visual dataset: {key}")
                assets = self.collections[key]
                meta = _metadata(_read(assets / "registration.json"))
                images = EntryImageStore(
                    assets / "images", dataset_id=key, api_prefix=f"/datasets/{key}", rag_build_id=meta["rag_build_id"],
                )
                for mode, files in VISUAL_FILES.items():
                    target = dest / mode / key
                    target.mkdir(parents=True)
                    for file in files:
                        source = (index / mode / key / file).resolve(strict=True)
                        if source.parent != index / mode / key or not source.is_file():
                            raise ValueError("invalid visual input location")
                        shutil.copy2(source, target / file)
                store = VisualStore.open(dest / "m1", images, meta["detail_build_id"])
                if {row.entity_id for row in store.entries} != set(images.images):
                    raise ValueError(f"incomplete visual catalog for {key}")
                manifest, _ = store.open_icons(dest / "m2")
                store.open_gallery(dest / "m2", manifest)
                added.add(key)
        return added

    def stage(self, target: Path, *, visuals: list[Path] | None = None) -> None:
        """Copy only the selected reader inputs, leaving all original builds untouched."""
        from elden_rag.evaluation.build.package import require_private_output

        require_private_output(target)
        target = target.resolve()
        catalog = self.registrations()
        sources = (self.tree, self.inputs, self.ui, *self.collections.values(), *(visuals or ()))
        if any(target.is_relative_to(source.resolve()) for source in sources):
            raise ValueError("bundle destination must be separate from its inputs")
        target.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=target.parent, prefix=".local-atlas-") as temp:
            dest = Path(temp) / "bundle"
            tree = dest / "tree"
            tree.mkdir(parents=True)
            _write(tree / "registry.json", catalog)
            for key in ("eldenring", "baseline"):
                shutil.copytree(self.tree / key, tree / key)
            for item in catalog["datasets"]:
                key = item["id"]
                print(f"Staging {key}", flush=True)
                if key not in self.collections:
                    shutil.copytree(self.tree / key, tree / key)
                    continue
                assets = self.collections[key]
                folder = dest / "collections" / key
                folder.mkdir(parents=True)
                _write(folder / "registration.json", item)
                if _digest(assets / "mod-items.json") != item["mod_items_sha256"]:
                    raise ValueError(f"changed collection for {key}")
                shutil.copy2(assets / "mod-items.json", folder / "mod-items.json")
                for subdir in ("rag", "detail"):
                    shutil.copytree(assets / "package" / subdir, folder / "package" / subdir)
                if (assets / "images").is_dir():
                    shutil.copytree(assets / "images", folder / "images")
            (dest / "inputs/data").mkdir(parents=True)
            for name in MEDIA:
                shutil.copytree(self.inputs / name, dest / "inputs" / name)
            added = self.add_visuals(dest / "inputs", visuals) if visuals else set()
            shutil.copytree(self.ui, dest / "ui")
            _write(dest / "atlas.json", {
                "format": "local-atlas-v1", "collections": list(self.collections), "visual_collections": sorted(added),
            })
            if Atlas.from_bundle(dest).registrations() != catalog:
                raise ValueError("staged registry differs from selected registrations")
            dest.rename(target)


def _warm_vanilla_routes(app) -> None:
    state = app.state
    pair = getattr(state, "repair_pair", None)
    if ("ELDEN_RAG_PUBLIC_BASE_URL" in os.environ or state.dataset_id != "eldenring" or pair is None
            or getattr(state.knowledge_facade, "search_service", None) is not state.search_service
            or state.search_service.repository is not pair.search
            or getattr(state.detail_projection_service, "repository", None) is not pair.detail
            or state.catalog_service.repository is not pair.detail or not pair.still_mounted()):
        raise PermissionError

    from fastapi.testclient import TestClient

    # Run the normal request gates, leaving startup and shutdown to Uvicorn.
    with closing(TestClient(
        app, base_url="http://127.0.0.1", client=("127.0.0.1", 0), follow_redirects=False,
    )) as client:
        response = client.get("/v1/map/routes", params={"limit": 1})
        response.raise_for_status()
        page = response.json()
    if (page.get("dataset_id") != "eldenring" or page.get("build_id") != pair.detail.build_id
            or page.get("availability") != "available" or not page.get("items")
            or state.repair_pair is not pair or not pair.revision or not pair.still_mounted()
            or pair.for_request() is not pair):
        raise RuntimeError


def warm_catalogs(app, *, local_map: bool = False) -> None:
    from elden_rag.interfaces.entry_suggestions import prepare_entry_suggestions
    from elden_rag.retrieval.base import SearchRequest

    for key, mounted in {"eldenring": app, **app.state.dataset_apps}.items():
        service = mounted.state.search_service
        catalog = mounted.state.catalog_service
        if service is None or catalog is None:
            continue
        try:
            sample = next(name for name in catalog.article_names.values() if name and len(name) <= 100)
            service.search(SearchRequest(query=sample, limit=1, limit_per_group=1))
            prepare_entry_suggestions(mounted)
            total = catalog.summary()["total"]
        except Exception as exc:
            print(f"Could not prime {key} ({type(exc).__name__})", file=sys.stderr)
            continue
        scope = ""
        if local_map and mounted is app and key == "eldenring":
            try:
                _warm_vanilla_routes(app)
            except Exception as exc:
                print(f"Could not prime local map ({type(exc).__name__})", file=sys.stderr)
            else:
                scope = " [local map warmed]"
        print(f"Ready {key} ({total} entries){scope}", flush=True)


def serve(
    atlas: Atlas, port: int, state: Path, data: Path, *, strict: bool, warm: bool,
    visual_root: Path | None = None, warm_local_map: bool = False,
) -> None:
    import uvicorn
    from elden_rag.application.search_service import SearchService
    from elden_rag.config import load_config
    from elden_rag.interfaces.api import create_app

    if not (atlas.ui / "index.html").is_file():
        raise ValueError("build web/dist or specify --ui")
    state.mkdir(parents=True, exist_ok=True)
    registry = atlas.registry(data, state)
    registry_path = state / "registry.json"
    _write(registry_path, registry)
    inputs = atlas.inputs
    visuals = visual_root or inputs
    config = ROOT / "config/rag/local-full.toml"
    os.environ.update(
        ELDEN_RAG_DATA_ROOT=str(data), ELDEN_RAG_VISUAL_ROOT=str(visuals / "m1"),
        ELDEN_RAG_VISUAL_ENCODER_ROOT=str(inputs / "encoder"),
        ELDEN_RAG_VISUAL_ENCODER_LAYOUT_SHA256=_digest(inputs / "encoder/encoder-layout.json"),
        ELDEN_RAG_ICON_ROOT=str(visuals / "m2"), ELDEN_RAG_ICON_GALLERY_ROOT=str(visuals / "m2"),
        ELDEN_RAG_INTENT_MODEL=str(inputs / "intent/model.json"),
        ELDEN_RAG_INTENT_SHA256=_digest(inputs / "intent/model.json"),
        ELDEN_RAG_SCALING_MANIFEST=str(inputs / "scaling/scaling-manifest.json"),
        ELDEN_RAG_SCALING_SHA256=_digest(inputs / "scaling/scaling-manifest.json"),
    )
    game = atlas.tree / "eldenring"
    rag = game / "rag"
    build = _read(rag / "current-manifest.json")["active_build_id"]
    print(f"Opening base {build} and {len(registry['datasets'])} additional datasets", flush=True)
    with SearchService.open(
        output_root=rag, config_path=config, project_root=ROOT, data_root=data,
        detail_output_root=game / "detail", hybrid_config_path=ROOT / "config/rag/hybrid-serving.toml",
        runtime_manifest_path=atlas.runtime,
        vector_manifest_path=rag / build / "hybrid/vector-manifest.json",
    ) as service:
        app = create_app(
            service, output_root=rag, project_root=ROOT, detail_output_root=game / "detail",
            config_path=config, datasets_config_path=registry_path, entry_images_root=inputs / "images/eldenring",
            optional_datasets=frozenset() if strict else frozenset(row["id"] for row in registry["datasets"]),
            ui_enabled=True, ui_dist=atlas.ui, mcp_enabled=False,
            feedback_config=replace(load_config(config).feedback, directory=str(state / "feedback/eldenring")),
        )
        if app.state.dataset_mount_errors:
            print("Unavailable datasets", app.state.dataset_mount_errors, file=sys.stderr)
        if warm:
            warm_catalogs(app, local_map=warm_local_map)
        print(f"Local preview http://127.0.0.1:{port}/ui/", flush=True)
        uvicorn.run(app, host="127.0.0.1", port=port, access_log=False)


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--tree", type=Path, help="Existing seven-library reader tree")
    mode.add_argument("--bundle", type=Path, help="A private bundle created with --stage")
    cli.add_argument("--inputs", type=Path, help="Bound local images, models and data")
    cli.add_argument("--collection", action="append", default=[], type=Path, help="Reviewed collection directory")
    cli.add_argument("--visual-index", action="append", default=[], type=Path,
                     help="Optional local M1/M2 package for a reviewed collection (repeatable)")
    cli.add_argument("--ui", type=Path)
    cli.add_argument("--stage", type=Path, help="Assemble a new private bundle without starting the server")
    cli.add_argument("--data-root", type=Path)
    cli.add_argument("--state", type=Path)
    cli.add_argument("--port", type=int, default=8765)
    warmup = cli.add_mutually_exclusive_group()
    warmup.add_argument("--cold", action="store_true", help="Skip local index warmup for cold-start measurements")
    warmup.add_argument("--warm-local-map", action="store_true", help="Also prime the base map for a private local reader")
    cli.add_argument("--strict", action="store_true", help="Abort if any registered library cannot be mounted")
    args = cli.parse_args()
    ui = args.ui.resolve(strict=True) if args.ui else None
    if args.bundle:
        if args.collection or args.inputs or args.stage or args.visual_index:
            cli.error("--bundle is already assembled")
        atlas = Atlas.from_bundle(args.bundle.resolve(strict=True), ui)
    else:
        if not args.inputs:
            cli.error("--tree requires --inputs")
        atlas = Atlas.from_roots(args.tree, args.inputs, args.collection, ui)
    if args.stage:
        atlas.stage(args.stage, visuals=args.visual_index)
        return
    if not 1 <= args.port <= 65535:
        cli.error("invalid port")
    state = (args.state or ROOT / "artifacts/rag/local-atlas" / str(args.port)).resolve()
    data = (args.data_root or atlas.inputs / "data").resolve(strict=True)
    if args.visual_index:
        state.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=state, prefix="indexes-") as folder:
            transient = Path(folder)
            for mode in VISUAL_FILES:
                shutil.copytree(atlas.inputs / mode, transient / mode)
            atlas.add_visuals(transient, args.visual_index)
            serve(atlas, args.port, state, data, strict=args.strict, warm=not args.cold,
                  visual_root=transient, warm_local_map=args.warm_local_map)
        return
    serve(atlas, args.port, state, data, strict=args.strict, warm=not args.cold,
          warm_local_map=args.warm_local_map)


if __name__ == "__main__":
    main()
