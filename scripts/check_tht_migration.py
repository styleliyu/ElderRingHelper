"""Stage-6 migration & rollback rehearsal for real The Hollow Throne releases:
2-dataset -> +THT v1 -> replace with THT v2 -> restore THT v1 -> remove THT back to 2-dataset.
"""
from __future__ import annotations

from argparse import ArgumentParser
from contextlib import closing
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from benchmark_tht_datasets import _check, _make_two_dataset_registry
from compare_search_responses import business
from elden_rag.evaluation.baseline.inputs import CONFIG, DATASETS, read, root, service, write
from elden_rag.evaluation.baseline.performance import verify_inputs
from elden_rag.evaluation.baseline.suite import fingerprint
from elden_rag.ingest.tht_audit import DATASET_ID
from elden_rag.interfaces.api import create_app
from verify_tht_integration import make_three_dataset_registry


def inspect_state(reg_path: Path, tht_release: Path | None, eval_suite: dict[str, Any]) -> dict[str, Any]:
    with closing(service("eldenring")) as main_svc:
        app = create_app(
            main_svc,
            output_root=root("eldenring", "rag"),
            detail_output_root=root("eldenring", "detail"),
            config_path=CONFIG,
            ui_enabled=False,
            ui_default_entry=False,
            datasets_config_path=reg_path,
        )
        with TestClient(app, base_url="https://testserver") as client:
            choices = client.get("/v1/datasets").json()["datasets"]
            prefix = f"/datasets/{DATASET_ID}/v1/"
            old: dict[str, str] = {}
            for choice in choices[:2]:
                api = choice["api_prefix"] + "/v1/"
                res = client.post(api + "search", json={"query": "名刀月隐"})
                res.raise_for_status()
                old[choice["id"]] = fingerprint(business(res.json()))
                # Verify strict cross-dataset isolation:
                # 1) THT-only IDs (e.g. Avatar Talisman er:accessory:1500) must return 404 in vanilla & convergence.
                _check(client.get(api + "entries/er:accessory:1500/detail").status_code == 404, "foreign tht talisman leaked")
                _check(client.get(api + "entries/er:goods:2007015/detail").status_code == 404, "foreign tht spell leaked")
                # 2) Same-ID collision er:weapon:3120000 is 404 in vanilla, Cyclops Greatsword in convergence, Storm King Sword only in THT.
                probe_312 = client.get(api + "entries/er:weapon:3120000/detail")
                if choice["id"] == "eldenring":
                    _check(probe_312.status_code == 404, "vanilla unexpectedly returned 3120000")
                else:
                    _check(probe_312.status_code == 200 and probe_312.json()["entry"]["name_zh"] != "风暴王剑", "convergence leaked THT 3120000")
            _check(tuple(old) == DATASETS, "old datasets missing")
            report: dict[str, Any] = {"old": old}

            if tht_release is None:
                _check(len(choices) == 2 and client.get(prefix + "health").status_code == 404, "wrong rollback state")
                return report

            expected_pub = read(tht_release / "publication.json")
            _check(len(choices) == 3 and choices[-1]["release"] == expected_pub["identity"], "wrong mounted THT release")
            build_id = read(tht_release / "rag/current-manifest.json")["active_build_id"]
            cat_all = client.post(prefix + "catalog", json={}).json()["total"]
            _check(cat_all == 4490, f"unexpected catalog total: {cat_all}")

            # Run independent THT evaluation suite
            pos_pass = 0
            pos_top1 = 0
            pos_failures: list[dict[str, Any]] = []
            for q in eval_suite["positive_queries"]:
                resp = client.post(prefix + "search", json={"query": q["query"]})
                resp.raise_for_status()
                body = resp.json()
                _check(body["build_id"] == build_id and not body.get("degraded_reason"), f"bad build/degraded: {q['id']}")
                hits = [r["entity_id"] for g in body["groups"] for r in g["results"]]
                rank = hits.index(q["expected_entity_id"]) + 1 if q["expected_entity_id"] in hits else None
                if rank == 1:
                    pos_top1 += 1
                if rank is not None and rank <= int(q["max_rank"]):
                    pos_pass += 1
                else:
                    pos_failures.append({"id": q["id"], "query": q["query"], "expected": q["expected_entity_id"], "top3": hits[:3]})

            neg_pass = 0
            neg_failures: list[dict[str, Any]] = []
            for q in eval_suite["negative_queries"]:
                resp = client.post(prefix + "search", json={"query": q["query"]})
                resp.raise_for_status()
                hits = [r["entity_id"] for g in resp.json()["groups"] for r in g["results"]]
                if len(hits) == 0:
                    neg_pass += 1
                else:
                    neg_failures.append({"id": q["id"], "query": q["query"], "top3": hits[:3]})

            # Verify one mod-native icon serves 200 WebP when mounted
            det = client.get(prefix + "entries/er:weapon:3120000/detail").json()
            img_ok = False
            if det.get("image") and det["image"].get("detail"):
                img_resp = client.get(det["image"]["detail"]["url"])
                img_ok = img_resp.status_code == 200 and img_resp.headers.get("content-type") == "image/webp"

            report.update(
                build=build_id,
                release=choices[-1]["release"],
                catalog_total=cat_all,
                image_served=img_ok,
                eval_positive={"total": len(eval_suite["positive_queries"]), "passed": pos_pass, "top1": pos_top1, "failures": pos_failures},
                eval_negative={"total": len(eval_suite["negative_queries"]), "passed": neg_pass, "failures": neg_failures},
            )
            return report


def run(out: Path, first: Path, second: Path, eval_path: Path) -> dict[str, Any]:
    verify_inputs()
    eval_suite = read(eval_path)
    out.mkdir(parents=True, exist_ok=False)
    regs: list[Path] = []
    for i, rel in enumerate((None, first, second)):
        sub = out / str(i)
        sub.mkdir()
        regs.append(make_three_dataset_registry(sub, rel, include_images=True) if rel else _make_two_dataset_registry(sub))

    sequence = ((0, None, "base_2ds"), (1, first, "mount_v1"), (2, second, "replace_v2"), (1, first, "restore_v1"), (0, None, "rollback_2ds"))
    reports = []
    for idx, rel, stage_name in sequence:
        rep = inspect_state(regs[idx], rel, eval_suite)
        rep["stage"] = stage_name
        reports.append(rep)

    write(out / "migration.json", reports)
    _check(all(r["old"] == reports[0]["old"] for r in reports), "old dataset response drift across migration!")
    _check(reports[1]["build"] == reports[3]["build"] and reports[1]["release"] == reports[3]["release"], "restore v1 mismatch")
    _check(reports[0]["old"] == reports[4]["old"], "rollback 2ds mismatch")
    _check(reports[1]["build"] != reports[2]["build"] and reports[1]["release"] != reports[2]["release"], "v2 replacement not distinct")
    for r in reports[1:4]:
        _check(r["eval_positive"]["passed"] == r["eval_positive"]["total"], f"eval positive failures: {r['eval_positive']['failures']}")
        _check(r["eval_negative"]["passed"] == r["eval_negative"]["total"], f"eval negative failures: {r['eval_negative']['failures']}")
        _check(r["image_served"] is True, "mod native icon not served")
    return {"status": "passed", "stages": [r["stage"] for r in reports], "v1_build": reports[1]["build"], "v2_build": reports[2]["build"]}


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("--eval", type=Path, default=Path("evals/v0.3.1/tht-standard.json"))
    args = parser.parse_args()
    summary = run(args.output, args.first, args.second, args.eval)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
