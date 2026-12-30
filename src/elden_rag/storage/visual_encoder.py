"""Verify both layouts of a SigLIP2 text tower against the same visual catalog."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Any

from elden_rag.storage.overlay import file_identity
from elden_rag.storage.visual_store import VisualFile, VisualFileVerifier, VisualManifest


_MAX_LAYOUT = 4096
_TABLE_BYTES = 256_000 * 768
_DIGEST = re.compile(r"[a-f0-9]{64}")
_HASHES = {"source_sha256", "tokenizer_sha256", "graph_sha256", "table_sha256"}


@dataclass(frozen=True, slots=True)
class EncoderBinding:
    model: VisualFile
    tokens: VisualFile
    table: VisualFile | None = None
    layout: VisualFile | None = None

    def check_current(self) -> None:
        for file in (self.model, self.tokens, self.table, self.layout):
            if file is not None:
                file.check_current()


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(pairs)
    if len(pairs) != len(obj):
        raise ValueError("duplicate visual layout field")
    return obj


def _metadata(file: VisualFile, manifest: VisualManifest) -> dict[str, str]:
    with file.path.open("rb") as stream:
        raw = stream.read(_MAX_LAYOUT + 1)
    if len(raw) > _MAX_LAYOUT or file_identity(file.path) != file.identity:
        raise ValueError("invalid or changed visual layout file")
    try:
        meta = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except RecursionError as exc:
        raise ValueError("invalid visual layout file") from exc
    if (not isinstance(meta, dict) or meta.keys() != _HASHES | {"schema"}
            or meta["schema"] != "m1-external-token-v1"
            or any(not isinstance(meta[k], str) or not _DIGEST.fullmatch(meta[k]) for k in _HASHES)
            or meta["source_sha256"] != manifest.encoder_sha256
            or meta["tokenizer_sha256"] != manifest.tokenizer_sha256):
        raise ValueError("visual layout does not match the requested text tower")
    return meta


def verify_encoder(
    root: Path, manifest: VisualManifest, files: VisualFileVerifier, layout_sha256: str | None,
) -> EncoderBinding:
    """The independent layout digest authorizes one graph and its local uint8 table."""
    if layout_sha256 is None:
        return EncoderBinding(
            files.require(root, "int8.onnx", manifest.encoder_sha256),
            files.require(root, "tokens.json", manifest.tokenizer_sha256),
        )
    if not _DIGEST.fullmatch(layout_sha256):
        raise ValueError("invalid visual encoder layout digest")
    folder = root.resolve(strict=True)
    # ORT opens tokens.u8 relative to the resolved graph. Check that the
    # verified files are the exact siblings that inference will open.
    for name in ("encoder-layout.json", "tokens.u8", "int8.onnx", "tokens.json"):
        path = folder / name
        if path.is_symlink() or path.resolve(strict=True) != path or not path.is_file():
            raise ValueError("invalid external visual encoder file")
    if ((folder / "encoder-layout.json").stat().st_size > _MAX_LAYOUT
            or (folder / "tokens.u8").stat().st_size != _TABLE_BYTES):
        raise ValueError("invalid visual layout or embedding table size")
    layout = files.require(folder, "encoder-layout.json", layout_sha256)
    meta = _metadata(layout, manifest)
    return EncoderBinding(
        files.require(folder, "int8.onnx", meta["graph_sha256"]),
        files.require(folder, "tokens.json", manifest.tokenizer_sha256),
        files.require(folder, "tokens.u8", meta["table_sha256"]),
        layout,
    )
