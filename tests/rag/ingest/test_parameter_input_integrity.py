"""Small, detached Param sources. No repository data is needed for these tests."""
import builtins
from collections import Counter
from hashlib import sha256
import io
import json
from pathlib import Path

import pytest
from test_convergence import param_file, source_tree

from elden_rag.ingest.convergence import (
    ConvergenceParamImporter, ConvergenceStructuredImporter, normalize, read_param,
)
from elden_rag.ingest.detail_mechanics import DetailParamImporter, PARAM_TABLE_ORDER
from elden_rag.ingest.structured_data import StructuredDataImporter, STRUCTURED_TABLE_ORDER


_IMPORTERS = [DetailParamImporter, StructuredDataImporter, ConvergenceParamImporter, ConvergenceStructuredImporter]
_ROW = b'<param><fields><field name="weight" type="f32" defaultValue="1"/></fields><rows><row id="5"/></rows></param>'


def _inputs(root: Path, importer: type) -> tuple[Path, tuple[str, ...]]:
    names = STRUCTURED_TABLE_ORDER if issubclass(importer, StructuredDataImporter) else PARAM_TABLE_ORDER
    tables = []
    for name in names:
        path = root / f"{name}.param.xml"
        path.write_bytes(_ROW)
        tables.append(dict(name=name, path=path.name, sha256=sha256(_ROW).hexdigest(), rows=1))
    manifest = root / "source.json"
    data = dict(schema_version=1, dataset_id="convergence", package_version="3.0.2.0",
                generated_at="2026-01-01", tables=tables,
                canonical_source=dict(sha256="1" * 64, regulation_version_code=11711000, extractor="fixture"))
    manifest.write_text(json.dumps(data), encoding="utf8")
    return manifest, names


def _watch_reads(monkeypatch: pytest.MonkeyPatch, before_open=None) -> Counter:
    counts = Counter()

    def track(original):
        def opened(path, *args, **kwargs):
            if isinstance(path, (str, Path)) and str(path).endswith(".param.xml"):
                target = Path(path)
                counts[target] += 1
                if before_open:
                    before_open(target, counts[target])
            return original(path, *args, **kwargs)
        return opened

    monkeypatch.setattr(io, "open", track(io.open))
    monkeypatch.setattr(builtins, "open", track(builtins.open))
    return counts


@pytest.mark.parametrize("importer", _IMPORTERS)
@pytest.mark.parametrize("reason", ["mismatch", "interrupt"])
def test_incomplete_tables_are_never_reused(tmp_path, monkeypatch, importer, reason):
    manifest, names = _inputs(tmp_path, importer)
    current = importer(tmp_path, manifest)
    second = tmp_path / f"{names[1]}.param.xml"

    def interrupt(path, count):
        if path == second:
            raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        if reason == "interrupt":
            _watch_reads(patch, interrupt)
        else:
            second.write_bytes(_ROW + b" ")
        with pytest.raises(KeyboardInterrupt if reason == "interrupt" else ValueError):
            current._load_tables()
    assert not current._tables and not current._manifest
    second.write_bytes(_ROW)
    assert set(current.input_manifest.table_rows) == set(names)
    assert current.table_paths == tuple(tmp_path / f"{name}.param.xml" for name in names)


@pytest.mark.parametrize("importer", _IMPORTERS)
def test_table_digest_and_rows_use_the_same_input(tmp_path, monkeypatch, importer):
    manifest, names = _inputs(tmp_path, importer)
    original = sha256(manifest.read_bytes()).hexdigest()
    current = importer(tmp_path, manifest)
    monkeypatch.chdir(tmp_path.parent)
    with monkeypatch.context() as patch:
        counts = _watch_reads(patch)
        before = current.input_manifest
    manifest.write_bytes(manifest.read_bytes() + b" ")
    assert current.input_manifest.source_manifest_sha256 == original == before.source_manifest_sha256
    assert counts == Counter({tmp_path / f"{name}.param.xml": 1 for name in names})


def test_parameter_identity_and_field_order_are_bound_to_one_read(tmp_path, monkeypatch):
    path = tmp_path / "source.param.xml"
    path.write_bytes(_ROW)

    def swap(target, count):
        if count == 2:
            with original_open(target, "wb") as changed:
                changed.write(_ROW.replace(b'id="5"', b'id="6"'))

    original_open = io.open
    fields = frozenset(("weight", "missing", "z", "a"))
    with monkeypatch.context() as patch:
        counts = _watch_reads(patch, swap)
        parsed = read_param(tmp_path, "source", fields)
    assert parsed.sha256 == sha256(_ROW).hexdigest()
    assert counts[path] == 1
    assert list(parsed.rows["5"].values) == sorted(fields)
    assert parsed.rows["5"].values == {"weight": 1.0, "missing": None, "z": None, "a": None}


def test_normalize_reuses_parameter_reads_and_counts_excluded_duplicate_rows(tmp_path, monkeypatch):
    source = source_tree(tmp_path / "source")
    param_file(source, "ItemLotParam_enemy", {}, [{"id": 9}, {"id": 9}, {"id": 9}])
    output = tmp_path / "result"
    with monkeypatch.context() as patch:
        counts = _watch_reads(patch)
        normalize(source, output)
    tables = json.loads((output / "source-manifest.json").read_bytes())["tables"]
    assert next(row["rows"] for row in tables if row["name"] == "ItemLotParam_enemy") == 3
    assert counts == Counter({source / "decoded/regulation-bin" / row["path"]: 1 for row in tables})
