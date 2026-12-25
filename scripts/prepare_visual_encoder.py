"""Prepare a reversible external token table for the approved M1 SigLIP2 encoder.

Run offline with Python 3.11 and onnx 1.19.0. Pin the printed layout_sha256
independently of the generated directory before opting into the new layout.
"""
from __future__ import annotations

import argparse
from collections.abc import Iterator
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from typing import Any


_GRAPH = "int8.onnx"
_TOKENIZER = "tokens.json"
_TABLE = "tokens.u8"
_LAYOUT = "encoder-layout.json"
_NAME = "m.text_model.embeddings.token_embedding.weight_quantized"
_SHAPE = (256000, 768)


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _verify(path: Path, expected: str) -> None:
    if not re.fullmatch("[0-9a-f]{64}", expected) or _digest(path) != expected:
        raise ValueError(f"SHA-256 mismatch for {path.name}")


def _load_onnx() -> Any:
    try:
        import onnx
    except ImportError as exc:
        raise RuntimeError("offline conversion requires onnx 1.19.0") from exc
    if onnx.__version__ != "1.19.0":
        raise RuntimeError("offline conversion requires onnx 1.19.0")
    return onnx


def _tensors(message: Any, tensor_type: type) -> Iterator[Any]:
    # Attributes, sparse tensors, functions and training subgraphs can also reference files.
    if isinstance(message, tensor_type):
        yield message
        return
    for field, value in message.ListFields():
        if field.message_type is not None:
            for child in value if field.is_repeated else (value,):
                yield from _tensors(child, tensor_type)


def _table(model: Any, onnx: Any) -> Any:
    if any(t.data_location or t.external_data for t in _tensors(model, onnx.TensorProto)):
        raise ValueError("source encoder must contain all tensor data inline")
    graph = model.graph
    tables = [t for t in graph.initializer if t.name == _NAME]
    if (len(tables) != 1 or tables[0].data_type != onnx.TensorProto.UINT8
            or tuple(tables[0].dims) != _SHAPE):
        raise ValueError("expected one uint8 SigLIP2 token table with the approved shape")
    users = [node for node in graph.node if _NAME in node.input]
    if (len(users) != 1 or users[0].op_type != "Gather" or users[0].input[0] != _NAME
            or users[0].attribute or users[0].domain):
        raise ValueError("unexpected token table consumer")
    return tables[0]


def _externalize(onnx: Any, source: Path, folder: Path) -> tuple[bool, str]:
    model = onnx.load_model(source, load_external_data=False)
    table = _table(model, onnx)
    explicit_location = table.HasField("data_location")
    data = table.raw_data
    size = _SHAPE[0] * _SHAPE[1]
    if len(data) != size:
        raise ValueError("wrong token table byte length")
    table_digest = hashlib.sha256(data).hexdigest()
    (folder / _TABLE).write_bytes(data)
    del data
    table.ClearField("raw_data")
    table.data_location = onnx.TensorProto.EXTERNAL
    for key, value in (("location", _TABLE), ("offset", "0"), ("length", str(size))):
        table.external_data.add(key=key, value=value)
    (folder / _GRAPH).write_bytes(model.SerializeToString(deterministic=True))
    return explicit_location, table_digest


def _round_trip(onnx: Any, source: Path, graph: Path, explicit_location: bool) -> None:
    onnx.checker.check_model(str(graph))
    restored = onnx.load_model(graph, load_external_data=True)
    table = _table(restored, onnx)
    if not explicit_location:
        table.ClearField("data_location")
    encoded = memoryview(restored.SerializeToString(deterministic=True))
    block = 1 << 20
    with source.open("rb") as stream:
        for start in range(0, len(encoded), block):
            if stream.read(block) != encoded[start:start + block]:
                raise ValueError("encoder failed byte-for-byte round trip")
        if stream.read(1):
            raise ValueError("encoder failed byte-for-byte round trip")


def _prepare(source: Path, folder: Path, encoder_sha256: str, tokenizer_sha256: str) -> str:
    onnx = _load_onnx()
    explicit, table_sha256 = _externalize(onnx, source / _GRAPH, folder)
    _verify(folder / _TABLE, table_sha256)
    _round_trip(onnx, source / _GRAPH, folder / _GRAPH, explicit)
    shutil.copyfile(source / _TOKENIZER, folder / _TOKENIZER)
    _verify(folder / _TOKENIZER, tokenizer_sha256)
    _verify(source / _GRAPH, encoder_sha256)
    _verify(source / _TOKENIZER, tokenizer_sha256)
    layout = {
        "schema": "m1-external-token-v1",
        "source_sha256": encoder_sha256,
        "tokenizer_sha256": tokenizer_sha256,
        "graph_sha256": _digest(folder / _GRAPH),
        "table_sha256": table_sha256,
    }
    payload = json.dumps(layout, sort_keys=True, separators=(",", ":")).encode("ascii")
    (folder / _LAYOUT).write_bytes(payload)
    return hashlib.sha256(payload).hexdigest()


def prepare(source: Path, output: Path, *, encoder_sha256: str, tokenizer_sha256: str) -> str:
    source = source.resolve(strict=True)
    if os.path.lexists(output):
        raise FileExistsError("output must be a new directory")
    output = output.resolve()
    if output.is_relative_to(source):
        raise ValueError("output must be outside the source directory")
    for name, expected in ((_GRAPH, encoder_sha256), (_TOKENIZER, tokenizer_sha256)):
        path = source / name
        if not path.is_file() or not path.resolve(strict=True).is_relative_to(source):
            raise ValueError(f"expected a local source file for {name}")
        _verify(path, expected)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=".visual-encoder-") as temp:
        stage = Path(temp) / "package"
        stage.mkdir()
        digest = _prepare(source, stage, encoder_sha256, tokenizer_sha256)
        if os.path.lexists(output):
            raise FileExistsError("output was created during conversion")
        stage.rename(output)
    return digest


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--encoder-sha256", required=True, type=str.lower)
    parser.add_argument("--tokenizer-sha256", required=True, type=str.lower)
    args = parser.parse_args(argv)
    try:
        digest = prepare(**vars(args))
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
    print(json.dumps({"layout_sha256": digest}))


if __name__ == "__main__":
    main()
