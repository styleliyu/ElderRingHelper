"""Export the pinned P2.3 BERT encoder to a local FP32 ONNX artifact.

This is an offline build utility.  It intentionally writes outside the
repository and is not imported by the normal application path.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from typing import Any


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def export_model(source: Path, output: Path) -> Path:
    try:
        import torch
        from transformers import AutoModel, AutoTokenizer
    except ImportError as exc:  # pragma: no cover - build-only dependency
        raise RuntimeError(
            "export requires the benchmark dependencies plus the onnx package"
        ) from exc

    source = source.resolve()
    output = output.resolve()
    if not source.is_dir():
        raise FileNotFoundError(f"model source does not exist: {source}")
    output.mkdir(parents=True, exist_ok=True)
    model_path = output / "model.onnx"
    manifest_path = output / "runtime-manifest.json"
    if model_path.exists() or manifest_path.exists():
        raise FileExistsError("refusing to overwrite an existing P2.3 ONNX artifact")

    tokenizer = AutoTokenizer.from_pretrained(source, local_files_only=True)
    model = AutoModel.from_pretrained(source, local_files_only=True)
    model.eval()

    class ClsEncoder(torch.nn.Module):
        def __init__(self, encoder: Any) -> None:
            super().__init__()
            self.encoder = encoder

        def forward(
            self,
            input_ids: Any,
            attention_mask: Any,
            token_type_ids: Any,
        ) -> Any:
            hidden = self.encoder(
                input_ids=input_ids,
                attention_mask=attention_mask,
                token_type_ids=token_type_ids,
                return_dict=True,
            ).last_hidden_state
            return hidden[:, 0, :]

    sample = tokenizer(
        ["为这个句子生成表示以用于检索相关文章：测试查询"],
        return_tensors="pt",
        padding=True,
        truncation=True,
        max_length=512,
    )
    token_type_ids = sample.get("token_type_ids")
    if token_type_ids is None:
        token_type_ids = torch.zeros_like(sample["input_ids"])
    with torch.inference_mode():
        torch.onnx.export(
            ClsEncoder(model),
            (sample["input_ids"], sample["attention_mask"], token_type_ids),
            model_path,
            input_names=["input_ids", "attention_mask", "token_type_ids"],
            output_names=["sentence_embedding"],
            dynamic_axes={
                "input_ids": {0: "batch", 1: "sequence"},
                "attention_mask": {0: "batch", 1: "sequence"},
                "token_type_ids": {0: "batch", 1: "sequence"},
                "sentence_embedding": {0: "batch"},
            },
            opset_version=17,
            do_constant_folding=True,
            dynamo=False,
        )

    tokenizer_path = source / "tokenizer.json"
    if not tokenizer_path.is_file():
        raise FileNotFoundError("pinned model has no tokenizer.json")
    _write_json_atomic(
        manifest_path,
        {
            "schema_version": 1,
            "runtime_version": "p2_3-onnx-fp32-v1",
            "model_id": "BAAI/bge-small-zh-v1.5",
            "revision": "7999e1d3359715c523056ef9478215996d62a620",
            "precision": "float32",
            "pooling": "cls",
            "normalization": "l2",
            "opset": 17,
            "model_file": model_path.name,
            "model_sha256": _sha256(model_path),
            "tokenizer_file": str(tokenizer_path),
            "tokenizer_sha256": _sha256(tokenizer_path),
            "source_config_sha256": _sha256(source / "config.json"),
        },
    )
    return manifest_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    manifest = export_model(args.source, args.output)
    print(manifest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
