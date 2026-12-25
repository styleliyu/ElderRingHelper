"""Exercise the release layout and its failure boundaries without the offline ONNX package."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

with pytest.MonkeyPatch.context() as imports:
    imports.syspath_prepend(str(Path(__file__).resolve().parents[3]))
    from scripts import prepare_visual_encoder as prepare


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class _Entries(list):
    def add(self, *, key, value):
        self.append((key, value))


class _Tensor:
    UINT8, EXTERNAL = 2, 1

    def __init__(self):
        self.name = prepare._NAME
        self.data_type = self.UINT8
        self.dims = (2, 3)
        self.raw_data = b"\x00\x01\xff\x03\x04\x05"
        self.data_location = 0
        self.external_data = _Entries()
        self.explicit = False

    def ClearField(self, key):
        if key == "raw_data":
            self.raw_data = b""
        elif key == "data_location":
            self.explicit = False

    def HasField(self, key):
        assert key == "data_location"
        return self.explicit


class _Message:
    def __init__(self, *messages):
        self.messages = messages

    def ListFields(self):
        for value in self.messages:
            yield SimpleNamespace(message_type=True, is_repeated=isinstance(value, list)), value


def _model():
    table = _Tensor()
    node = SimpleNamespace(input=[table.name, "ids"], op_type="Gather", attribute=[], domain="")
    graph = SimpleNamespace(initializer=[table], node=[node])
    model = _Message(_Message(graph.initializer))
    model.graph = graph
    model.SerializeToString = lambda deterministic: (
        json.dumps(table.external_data).encode() if table.data_location else
        b"inline-" + table.raw_data + (b"-explicit" if table.explicit else b"")
    )
    return model


@pytest.fixture
def package(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    model = _model()
    (source / "int8.onnx").write_bytes(model.SerializeToString(deterministic=True))
    (source / "tokens.json").write_bytes(b'{"version":"fixture"}')
    monkeypatch.setattr(prepare, "_SHAPE", (2, 3))

    def load(path, *, load_external_data):
        if path.parent == source:
            assert not load_external_data
            return model
        assert load_external_data
        restored = _model()
        tensor = restored.graph.initializer[0]
        tensor.raw_data = (path.parent / "tokens.u8").read_bytes()
        tensor.explicit = True
        return restored

    def check(path):
        assert json.loads(Path(path).read_bytes()) == [
            ["location", "tokens.u8"], ["offset", "0"], ["length", "6"],
        ]
        assert not model.graph.initializer[0].raw_data

    onnx = SimpleNamespace(TensorProto=_Tensor, checker=SimpleNamespace(check_model=check),
                           load_model=load, __version__="1.19.0")
    monkeypatch.setitem(sys.modules, "onnx", onnx)
    options = {
        "source": source, "output": tmp_path / "new",
        "encoder_sha256": _sha((source / "int8.onnx").read_bytes()),
        "tokenizer_sha256": _sha((source / "tokens.json").read_bytes()),
    }
    return options, model, onnx


@pytest.mark.parametrize("explicit", [False, True])
def test_cli_creates_only_bound_external_layout(package, explicit, capsys):
    options, model, _ = package
    source, output = options["source"], options["output"]
    table = model.graph.initializer[0]
    table.explicit = explicit
    raw = table.raw_data
    (source / "int8.onnx").write_bytes(model.SerializeToString(deterministic=True))
    original = {p.name: p.read_bytes() for p in source.iterdir()}
    prepare.main([
        "--source", str(source), "--output", str(output),
        "--encoder-sha256", _sha(original["int8.onnx"]).upper(),
        "--tokenizer-sha256", options["tokenizer_sha256"],
    ])
    assert {p.name for p in output.iterdir()} == {"encoder-layout.json", "int8.onnx", "tokens.u8", "tokens.json"}
    payload = (output / "encoder-layout.json").read_bytes()
    assert json.loads(capsys.readouterr().out) == {"layout_sha256": _sha(payload)}
    assert json.loads(payload) == {
        "schema": "m1-external-token-v1", "source_sha256": _sha(original["int8.onnx"]),
        "tokenizer_sha256": options["tokenizer_sha256"],
        "graph_sha256": _sha((output / "int8.onnx").read_bytes()), "table_sha256": _sha(raw),
    }
    assert (output / "tokens.u8").read_bytes() == raw
    assert (output / "tokens.json").read_bytes() == original["tokens.json"]
    assert {p.name: p.read_bytes() for p in source.iterdir()} == original


@pytest.mark.parametrize("key", ["encoder_sha256", "tokenizer_sha256"])
def test_refuses_untrusted_inputs_before_importing_onnx(package, key, monkeypatch):
    options, _, _ = package
    options[key] = "0" * 64
    monkeypatch.setitem(sys.modules, "onnx", None)
    with pytest.raises(ValueError, match="SHA-256"):
        prepare.prepare(**options)
    assert not options["output"].exists()


@pytest.mark.parametrize("dependency", [None, SimpleNamespace(__version__="0.1")])
def test_requires_explicit_offline_toolchain_only_during_conversion(package, dependency, monkeypatch):
    options, _, _ = package
    monkeypatch.setitem(sys.modules, "onnx", dependency)
    with pytest.raises(RuntimeError, match="1.19.0"):
        prepare.prepare(**options)
    assert list(options["source"].parent.iterdir()) == [options["source"]]


def test_refuses_existing_output_and_nested_destination(package):
    options, _, _ = package
    options["output"].mkdir()
    marker = options["output"] / "encoder-layout.json"
    marker.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        prepare.prepare(**options)
    assert marker.read_bytes() == b"existing"
    options["output"] = options["source"] / "nested" / "new"
    with pytest.raises(ValueError, match="outside"):
        prepare.prepare(**options)
    assert not (options["source"] / "nested").exists()


@pytest.mark.parametrize("failure", ["nested", "external", "shape", "dtype", "duplicate", "raw", "consumer"])
def test_rejects_external_references_and_unexpected_lookups(package, failure):
    options, model, _ = package
    table = model.graph.initializer[0]
    if failure == "nested":
        extra = _Tensor()
        extra.external_data.add(key="location", value="decoy")
        model.messages += (_Message([_Message(extra)]),)
    elif failure == "external":
        table.data_location = table.EXTERNAL
    elif failure == "shape":
        table.dims = (3, 2)
    elif failure == "dtype":
        table.data_type = 3
    elif failure == "duplicate":
        model.graph.initializer.append(_Tensor())
    elif failure == "raw":
        table.raw_data = b"wrong"
    else:
        model.graph.node[0].op_type = "Identity"
    with pytest.raises(ValueError, match="inline|token table"):
        prepare.prepare(**options)
    assert list(options["source"].parent.iterdir()) == [options["source"]]


@pytest.mark.parametrize("bad", [b"short", b"inline-\x00\x01\xff\x03\x04\x05extra"])
def test_refuses_nonidentical_round_trip_and_discards_staging(package, monkeypatch, bad):
    options, _, onnx = package
    real_load = onnx.load_model

    def load(path, *, load_external_data):
        model = real_load(path, load_external_data=load_external_data)
        if load_external_data:
            model.SerializeToString = lambda deterministic: bad
        return model

    monkeypatch.setattr(onnx, "load_model", load)
    with pytest.raises(ValueError, match="round trip"):
        prepare.prepare(**options)
    assert list(options["source"].parent.iterdir()) == [options["source"]]


@pytest.mark.parametrize("filename", ["tokens.json", "int8.onnx"])
def test_source_changed_after_copy_never_publishes(package, monkeypatch, filename):
    options, _, _ = package
    copy = prepare.shutil.copyfile

    def change_source(src, dst):
        copy(src, dst)
        (options["source"] / filename).write_bytes(b"updated while copying")

    monkeypatch.setattr(prepare.shutil, "copyfile", change_source)
    with pytest.raises(ValueError, match="SHA-256"):
        prepare.prepare(**options)
    assert list(options["source"].parent.iterdir()) == [options["source"]]


def test_competing_publication_is_not_replaced(package, monkeypatch):
    options, _, onnx = package
    marker = options["output"] / "other"

    def publish_elsewhere(path):
        marker.parent.mkdir()
        marker.write_text("existing", encoding="ascii")

    monkeypatch.setattr(onnx.checker, "check_model", publish_elsewhere)
    with pytest.raises(FileExistsError, match="during conversion"):
        prepare.prepare(**options)
    assert list(marker.parent.iterdir()) == [marker]
    assert marker.read_text(encoding="ascii") == "existing"
