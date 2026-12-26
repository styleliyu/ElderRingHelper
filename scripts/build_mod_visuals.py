"""Build one offline, version-bound M1/M2 index from a prepared Mod collection.

Supply the complete private output of prepare_mod_collection.py, not a directory
of downloaded pictures. Only registered detail icons enter the image encoder.
The output contains m1/<dataset> and m2/<dataset>, without copies of any model.
"""
from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np

from elden_rag.domain.dataset import Publication
from elden_rag.domain.multimodal import VisualBuild
from elden_rag.evaluation.build.mod_guide import check_guide
from elden_rag.evaluation.build.package import require_private_output
from elden_rag.ingest.mod_guide import load_guide
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.entry_images import EntryImageStore
from elden_rag.storage.mod_items import check_mod_sources, read_mod_items
from elden_rag.storage.visual_store import IconManifest, VisualEntry, VisualManifest, VisualStore, verified_file


MODEL = "google/siglip2-base-patch16-224"
REVISION = "75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2"
# M1 identifies the original text tower even when serving its split-table layout.
TEXT_SHA = "58e034b0a44e678173b3a8fba99510108c2e2aa4cf2f306c6273541a147ca7d6"
TOKENS_SHA = "1de36bea24b2b16b25cc27a4b5ea9c86e2e2ecc3c018cb7d5338f0030d84e4bb"
VISION_SHA = "00c41a2e23f878c2370eb43dc61567856211ac5699d24a5a28008607e847ac94"
WEIGHTS_SHA = "612923381c76ec5a9bed335d1c48827e3f2e506ac31b044b63b2031fadee6a0b"
CONFIG_SHA = "fe8b5fe6d5734360678fd71c11c21e1ea3364bd8598d34295d9206335973ffd7"
Encode = Callable[[np.ndarray], np.ndarray]


@dataclass(frozen=True)
class Collection:
    build: VisualBuild
    images: EntryImageStore
    entries: tuple[VisualEntry, ...]
    assets: dict[str, Path]


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate registration key")
    return obj


def _inside(root: Path, relative: str) -> Path:
    path = root / relative
    if path.resolve(strict=True) != path or path.is_symlink():
        raise ValueError(f"unexpected linked collection asset: {relative}")
    return path


def read_collection(root: Path) -> Collection:
    root = root.resolve(strict=True)
    record = json.loads(_inside(root, "registration.json").read_bytes(), object_pairs_hook=_unique)
    source = _inside(root, "source")
    package = check_guide(_inside(root, "package"), source)
    owner = package.publication.identity
    rag, detail = (package.report[key] for key in ("rag_build_id", "detail_build_id"))
    if (record["id"] != owner.dataset or record["version"] != owner.release
            or record["rag_build_id"] != rag or record["detail_build_id"] != detail
            or Publication.model_validate(record["publication"]) != package.publication
            or package.publication.scope != "excerpt" or package.publication.baseline is not None
            or record.get("image_mapping_manifest")):
        raise ValueError("registration does not match the independent guide")
    # Relocatable inputs are identified by the release and its hashes. Never
    # follow absolute paths from the original machine's registration.
    _inside(root, "images/manifest.json")
    images = EntryImageStore(
        _inside(root, "images"), dataset_id=owner.dataset, rag_build_id=rag,
        api_prefix=f"/datasets/{owner.dataset}",
    )
    rows = {f"er:{row.kind}:{owner.dataset}-{row.slug}": row for row in load_guide(source).rows}
    items = read_mod_items(
        _inside(root, "mod-items.json"), digest=record["mod_items_sha256"], dataset=owner.dataset,
        edition=owner.release, rag_build=rag, detail_build=detail, article_ids=rows, images=images,
    )
    with DetailReadOnlyRepository.open_current(package.directory / "detail") as repo:
        check_mod_sources(items, owner, repo)
    build = VisualBuild(
        dataset_id=owner.dataset, rag_build_id=rag, detail_build_id=detail,
        image_manifest_sha256=images.manifest_sha256, mapping_manifest_sha256=None,
    )
    assets: dict[str, Path] = {}
    entries = []
    for eid, icon in sorted(images.images.items()):
        path = images.detail_path(icon)
        if path is None or not path.resolve(strict=True).is_relative_to(root / "images"):
            raise ValueError("unbound Mod icon")
        digest = _digest(path)
        assets.setdefault(digest, path)
        row = rows[eid]
        entries.append(VisualEntry(
            entity_id=eid, entity_type=row.kind, name=row.zh, name_en=row.en,
            aliases=tuple(dict.fromkeys((row.en, *row.aliases))), asset_sha256=digest,
        ))
    return Collection(build, images, tuple(entries), assets)


def _encoder(root: Path, device: str) -> Encode:
    revision = json.loads((root / "revision.json").read_bytes())
    if (revision.get("id"), revision.get("sha")) != (MODEL, REVISION):
        raise ValueError("unexpected local SigLIP2 revision")
    verified_file(root, "text/int8.onnx", TEXT_SHA)
    verified_file(root, "text/tokens.json", TOKENS_SHA)
    if device == "cpu":
        path = verified_file(root, "vision/fp32.onnx", VISION_SHA)
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        session = ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])

        def cpu(batch: np.ndarray) -> np.ndarray:
            # The verified FP32 export has a fixed batch dimension of one.
            return np.stack([session.run(["embedding"], {"pixels": x[None]})[0][0] for x in batch])

        return cpu
    if device != "cuda":
        raise ValueError("expected cpu or cuda")
    verified_file(root, "config.json", CONFIG_SHA)
    verified_file(root, "model.safetensors", WEIGHTS_SHA)
    os.environ["HF_HUB_OFFLINE"] = "1"
    import torch
    from transformers import SiglipVisionModel

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA unavailable; use --device cpu")
    torch.set_num_threads(1)
    free, total = torch.cuda.mem_get_info(0)
    if free < 2 * 1024**3:
        raise RuntimeError("low CUDA memory; use --device cpu")
    torch.cuda.set_per_process_memory_fraction(min(0.25, 1536 * 1024**2 / total), 0)
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    model, info = SiglipVisionModel.from_pretrained(
        root, local_files_only=True, use_safetensors=True, output_loading_info=True,
    )
    if info["missing_keys"] or info["mismatched_keys"]:
        raise ValueError("incomplete SigLIP2 vision weights")
    model.eval().to(device="cuda:0", dtype=torch.float32)

    def cuda(batch: np.ndarray) -> np.ndarray:
        with torch.inference_mode():
            pixels = torch.from_numpy(batch).to("cuda:0")
            return model(pixel_values=pixels).pooler_output.cpu().numpy()

    return cuda


def _pixels(path: Path, expected: str) -> np.ndarray:
    from PIL import Image

    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError("Mod icon changed during encoding")
    with Image.open(BytesIO(raw), formats=["WEBP"]) as image:
        if max(image.size) > 1280 or getattr(image, "is_animated", False):
            raise ValueError("expected a bounded still icon")
        rgba = image.convert("RGBA")
        low, high = rgba.getchannel("A").getextrema()
        if low != 0 or high == 0:
            raise ValueError("expected a visible icon with a transparent background")
        return np.asarray(rgba.convert("RGBa").resize((224, 224), Image.Resampling.BILINEAR))


def _features(assets: dict[str, Path], encode: Encode) -> tuple[np.ndarray, np.ndarray]:
    vectors = np.empty((2, len(assets), 768), dtype=np.float16)
    gallery = np.empty((len(assets), 32, 32, 4), dtype=np.uint8)
    backgrounds = np.array([0, 34], dtype=np.float32).reshape(2, 1, 1, 1)
    for index, digest in enumerate(sorted(assets)):
        rgba = _pixels(assets[digest], digest)
        gallery[index] = np.rint(rgba.reshape(32, 7, 32, 7, 4).mean(axis=(1, 3), dtype=np.float32))
        alpha = rgba[..., 3:].astype(np.float32) / 255
        rgb = (rgba[..., :3] + (1 - alpha) * backgrounds).clip(0, 255)
        batch = np.ascontiguousarray((rgb / 127.5 - 1).transpose(0, 3, 1, 2))
        features = encode(batch)
        if features.shape != (2, 768) or not np.isfinite(features).all():
            raise ValueError("invalid SigLIP2 embedding")
        norms = np.linalg.norm(features, axis=1, keepdims=True)
        if not (norms > 0).all():
            raise ValueError("empty SigLIP2 embedding")
        vectors[:, index] = features / norms
        if (index + 1) % 32 == 0 or index + 1 == len(assets):
            print(f"Encoded {index + 1}/{len(assets)} unique icons", file=sys.stderr, flush=True)
    return vectors, gallery


def _write(folder: Path, source: Collection, encode: Encode) -> None:
    dataset = source.build.dataset_id
    m1, m2 = folder / "m1" / dataset, folder / "m2" / dataset
    m1.mkdir(parents=True)
    m2.mkdir(parents=True)
    vectors, gallery = _features(source.assets, encode)
    entries = json.dumps([row.model_dump() for row in source.entries], ensure_ascii=False, sort_keys=True).encode()
    (m1 / "entries.json").write_bytes(entries)
    np.save(m1 / "vectors.npy", vectors[0], allow_pickle=False)
    np.save(m2 / "vectors.npy", vectors[1], allow_pickle=False)
    np.save(m2 / "gallery.npy", gallery, allow_pickle=False)
    common = dict(build=source.build, model=MODEL, revision=REVISION, entries_sha256=sha256(entries).hexdigest())
    # Reuse the existing release's text-tower calibration and pixel match threshold.
    visual = VisualManifest(
        **common, schema_version=1, preprocessing="black-premultiplied-bilinear-224-v1",
        encoder_sha256=TEXT_SHA, tokenizer_sha256=TOKENS_SHA, vectors_sha256=_digest(m1 / "vectors.npy"),
        threshold=0.09476231038570405, strong_threshold=0.12640988551679877,
    )
    icon = IconManifest(
        **common, schema_version=2, preprocessing="charcoal-34-bilinear-224-v1",
        vectors_sha256=_digest(m2 / "vectors.npy"), gallery_sha256=_digest(m2 / "gallery.npy"), threshold=0.98,
    )
    (m1 / "visual-manifest.json").write_text(visual.model_dump_json(indent=2), encoding="utf-8")
    (m2 / "icon-manifest.json").write_text(icon.model_dump_json(indent=2), encoding="utf-8")


def _verify(folder: Path, source: Collection) -> None:
    store = VisualStore.open(folder / "m1", source.images, source.build.detail_build_id)
    manifest, _ = store.open_icons(folder / "m2")
    store.open_gallery(folder / "m2", manifest)
    if store.entries != source.entries or store.keys != tuple(sorted(source.assets)):
        raise ValueError("visual entry bindings changed")


def build(collection: Path, output: Path, model_root: Path, device: str = "cpu") -> dict:
    require_private_output(output)
    destination = output.resolve()
    collection, model_root = collection.resolve(strict=True), model_root.resolve(strict=True)
    if any(destination.is_relative_to(path) for path in (collection, model_root)):
        raise ValueError("keep visual output separate from all inputs")
    source = read_collection(collection)
    encode = _encoder(model_root, device)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent, prefix=".mod-visuals-") as temp:
        folder = Path(temp) / "indexes"
        _write(folder, source, encode)
        _verify(folder, read_collection(collection))
        if destination.exists():
            raise FileExistsError("output already exists")
        folder.rename(destination)
    return dict(dataset=source.build.dataset_id, entries=len(source.entries), icons=len(source.assets),
                build=source.build.model_dump(), device=device)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("collection", "output", "model-root"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    print(json.dumps(build(**vars(parser.parse_args())), ensure_ascii=False))
