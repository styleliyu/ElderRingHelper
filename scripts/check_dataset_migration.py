"""Exercise v1 -> v2 -> replacement -> rollback without activating any live pointer."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient

from benchmark_datasets import check, registration
from compare_search_responses import business
from elden_rag.evaluation.baseline.http import registry
from elden_rag.evaluation.baseline.inputs import CONFIG, DATASETS, read, root, service, write
from elden_rag.evaluation.baseline.performance import verify_inputs
from elden_rag.evaluation.baseline.suite import fingerprint
from elden_rag.interfaces.api import create_app


def inspect(path: Path, sample: Path | None) -> dict:
    with closing(service("eldenring")) as main:
        app = create_app(main, output_root=root("eldenring", "rag"), detail_output_root=root("eldenring", "detail"),
                         config_path=CONFIG, ui_enabled=False, ui_default_entry=False, datasets_config_path=path)
        with TestClient(app, base_url="https://testserver") as client:
            choices = client.get("/v1/datasets").json()["datasets"]
            prefix = "/datasets/sample/v1/"
            old = {}
            for choice in choices[:2]:
                api = choice["api_prefix"] + "/v1/"
                result = client.post(api + "search", json={"query": "名刀月隐"})
                result.raise_for_status()
                old[choice["id"]] = fingerprint(business(result.json()))
                check(client.get(api + "entries/er:weapon:sample-0/detail").status_code == 404, "foreign detail")
            check(tuple(old) == DATASETS, "old datasets missing")
            report = dict(old=old)
            if not sample:
                check(len(choices) == 2 and client.get(prefix + "health").status_code == 404, "wrong rollback")
                return report

            rows = read(sample / "records.json")
            check(len(choices) == 3 and choices[-1]["release"] == read(sample / "publication.json")["identity"],
                  "wrong release")
            check(client.post(prefix + "catalog", json={}).json()["total"] == len(rows), "wrong catalog")
            build = read(sample / "rag/current-manifest.json")["active_build_id"]
            scores = {}
            for lang in ("zh", "en"):
                ranks = []
                for i in range(32):
                    item = rows[i * (len(rows) - 1) // 31]
                    response = client.post(prefix + "search", json={"query": item[lang], "entity_types": ["weapon"]})
                    if response.is_error:
                        raise ValueError((item[lang], response.status_code, response.text[:500]))
                    response.raise_for_status()
                    result = response.json()
                    check(result["build_id"] == build and not result.get("degraded_reason"), "incorrect build")
                    hits = [r["entity_id"] for g in result["groups"] for r in g["results"]]
                    ranks.append(hits.index(item["id"]) + 1 if item["id"] in hits else None)
                scores[lang] = dict(total=len(ranks), top1=ranks.count(1), misses=ranks.count(None))
            excluded = client.post(prefix + "search", json={"query": rows[0]["zh"], "entity_types": ["armor"]})
            excluded.raise_for_status()
            check(not excluded.json()["total"], "type scope leaked")
            probe = client.get(prefix + "entries/er:weapon:sample-2047/detail")
            check(probe.status_code == (200 if len(rows) >= 2048 else 404), "stale detail")
            report.update(build=build, scores=scores, total=len(rows), release=choices[-1]["release"])
            return report


def run(out: Path, first: Path, second: Path) -> None:
    verify_inputs()
    out.mkdir(parents=True, exist_ok=False)
    paths = []
    for i, sample in enumerate((None, first, second)):
        directory = out / str(i)
        directory.mkdir()
        paths.append(registration(directory, sample) if sample else registry(directory))
    reports = [inspect(paths[i], sample) for i, sample in ((0, None), (1, first), (2, second), (1, first), (0, None))]
    write(out / "migration.json", reports)
    check(all(r["old"] == reports[0]["old"] for r in reports), "old response drift")
    check(reports[1] == reports[3] and reports[0] == reports[4], "rollback mismatch")
    check(reports[1]["build"] != reports[2]["build"] and reports[1]["release"] != reports[2]["release"],
          "replacement not distinct")
    check(all(s["top1"] == s["total"] for r in reports[1:4] for s in r["scores"].values()), "exact name misses")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for key in ("output", "first", "second"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    run(args.output, args.first, args.second)
