import importlib.util
import io
import json
from pathlib import Path
import sys

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/search_source_dataset.py"
spec = importlib.util.spec_from_file_location("source_search_cli", SCRIPT)
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)


class Session:
    def __init__(self):
        self.queries = []
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.closed = True

    def search(self, query, limit=8):
        if not isinstance(query, str) or not query or isinstance(limit, bool):
            raise cli.SourceSearchRequestError("invalid query/limit")
        self.queries.append((query, limit))
        return {"status": "matched", "query": query, "results": []}


def test_jsonl_keeps_one_session_and_survives_invalid_requests(monkeypatch):
    session, opened = Session(), []
    def open_dataset(path):
        opened.append(path)
        return session
    output = io.StringIO()
    monkeypatch.setattr(cli.SourceSearchService, "open", open_dataset)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--dataset-root", "explicit-local-dataset", "--jsonl"])
    monkeypatch.setattr(sys, "stdin", io.StringIO('晨星长剑\n{"query": "第二次查询", "limit": 3}\n{"query": null}\n{"query": "失效", "limit": true}\n{"wrong": 1}\n最后一次\n'))
    monkeypatch.setattr(sys, "stdout", output)
    assert cli.main() == 0
    responses = [json.loads(line) for line in output.getvalue().splitlines()]
    assert len(opened) == 1
    assert session.queries == [("晨星长剑", 8), ("第二次查询", 3), ("最后一次", 8)]
    assert [row["status"] for row in responses] == ["matched", "matched", "invalid_request", "invalid_request", "invalid_request", "matched"]
    assert session.closed


@pytest.mark.parametrize("extra", [[], ["--jsonl", "query"], ["--limit", "0", "query"], [""]])
def test_invalid_cli_arguments_do_not_load_resources(extra, monkeypatch):
    def fail(*args):
        raise AssertionError("must not open a dataset for invalid arguments")
    monkeypatch.setattr(cli.SourceSearchService, "open", fail)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--dataset-root", "explicit-local-dataset", *extra])
    with pytest.raises(SystemExit) as error:
        cli.main()
    assert error.value.code == 2


@pytest.mark.parametrize("error", [ValueError("encoder returned a nonfinite vector"), TypeError("source record is invalid")])
def test_internal_failures_are_not_mislabeled_as_invalid_queries(error, monkeypatch):
    session = Session()
    def fail(*args, **kwargs):
        raise error
    session.search = fail
    monkeypatch.setattr(cli.SourceSearchService, "open", lambda *args: session)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--dataset-root", "explicit-local-dataset", "--jsonl"])
    monkeypatch.setattr(sys, "stdin", io.StringIO("真实查询\n"))
    with pytest.raises(type(error), match=str(error)):
        cli.main()
    assert session.closed


def test_cli_passes_explicit_prepared_cache_to_its_session(monkeypatch):
    session, opened = Session(), []
    def open_dataset(path, **options):
        opened.append((path, options))
        return session
    monkeypatch.setattr(cli.SourceSearchService, "open", open_dataset)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--dataset-root", "dataset", "--cache-root", "prepared/cache", "晨星长剑"])
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    assert cli.main() == 0
    assert opened == [(Path("dataset"), {"cache_root": Path("prepared/cache")})]
    assert session.closed
