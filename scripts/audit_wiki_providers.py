"""Reproduce missing vanilla provider keys without registering or serving any candidates.

    uv run --offline --no-sync python -m scripts.audit_wiki_providers --release VANILLA_DIR

--run NAME creates private review inputs. --check-run NAME regenerates them in
memory and verifies every byte. Neither mode accepts a provider decision.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory

from elden_rag.application.catalog import CatalogService
from elden_rag.evaluation.player_coverage import require_ignored
from elden_rag.ingest.player_acquisition import REVISION, file_hash, read_param, read_tsv, verify_snapshot
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.provider_audit import digest, pinned_manifest, read_review_data
from scripts.wiki_provider_bosses import literal_tables, review_rewards
from scripts.wiki_provider_shops import review_shops


ROOT = Path(__file__).resolve().parents[1]
TSVS = ("shop_rows", "merchant_shops", "shop_open_ranges", "bell_handins", "flag_lots")
LITERALS = "greenfield/eldenring/tables/boss_reward_lots.py"
PROJECTIONS = ("asset-manifest", "npc-instances", "event-awards", "event-initializers", "dialogue-calls",
               "dialogue-commands", "parse-errors")


def snapshot(directory: Path, names: tuple[str, ...], regulation: str) -> tuple[str, dict]:
    manifest = json.loads((directory / "manifest.json").read_bytes())
    if (manifest["source_kind"] != "local_original_game" or manifest["scope"] != "local-full"
            or manifest["status"] != "collected" or manifest["license"] != "游戏专有内容"
            or manifest["archive_headers"]["regulation.bin"] != regulation):
        raise ValueError("snapshot identity mismatch")
    files = {r["path"]: r for r in manifest["files"]}
    if len(files) != len(manifest["files"]):
        raise ValueError("duplicate snapshot file")
    digests = {}
    for name in names:
        path = directory / (name + ".jsonl")
        expected = files[path.name]
        if (path.resolve() != path or path.stat().st_size != expected["bytes"]
                or file_hash(path) != expected["sha256"]):
            raise ValueError("snapshot file mismatch")
        digests[name] = expected["sha256"]
    return manifest["game_version"], digests


def local_rows(directory: Path, names: tuple[str, ...]) -> dict:
    rows = {}
    for name in names:
        with (directory / (name + ".jsonl")).open(encoding="utf-8") as stream:
            rows[name] = [json.loads(line) for line in stream]
    assets = {r["path"]: r["sha256"] for r in rows["asset-manifest"]}
    if (len(assets) != len(rows["asset-manifest"]) or rows["parse-errors"]
            or any(not records for key, records in rows.items() if key != "parse-errors")):
        raise ValueError("incomplete game projection")
    for name, records in rows.items():
        if name == "asset-manifest":
            continue
        for record in records:
            for step in (record, *record.get("argument_call_chain", [])):
                if assets[step["asset_path"]] != step["asset_sha256"]:
                    raise ValueError("asset digest mismatch")
            if "target_event_id" in record and assets[record["target_asset_path"]] != record["target_asset_sha256"]:
                raise ValueError("effective event digest mismatch")
            if name not in ("npc-instances", "event-initializers") and record["conditions_status"] != "unreviewed":
                raise ValueError("condition review changed")
    if (any(r["bank"] != 6 for r in rows["dialogue-calls"])
            or any((r["bank"], r["command_id"]) != (1, 104) for r in rows["dialogue-commands"])
            or any(r["bank"] != 2000 or r["instruction_id"] not in (0, 6) for r in rows["event-initializers"])
            or any(r["bank"] != 2003 or r["instruction_id"] not in (4, 36) for r in rows["event-awards"])):
        raise ValueError("command projection changed")
    return rows


def sources(manifest: dict) -> tuple[dict, dict, dict, dict, dict]:
    source = ROOT / "data/sources"
    params = source / "eldenring-local-params/regulation-bin"
    p10 = source / "p10-acquisition"
    tables, original = p10 / "archipelago-b8173e6-tables", p10 / "archipelago-b8173e6"
    maps, enemies = p10 / "local-game-v13", p10 / "local-game-enemies-v1"
    verify_snapshot(tables, required=tuple(f"greenfield/{name}.tsv" for name in TSVS))
    verify_snapshot(original, required=(LITERALS,))
    files = {name: params / (name + ".param.xml") for name in (
        "NpcParam", "ItemLotParam_map", "ItemLotParam_enemy", "ShopLineupParam", "EquipMtrlSetParam",
    )}
    regulation = params.parent / "regulation.bin"
    bound = {r["role"]: r for r in manifest["enemy_input_manifest"]["files"]}
    for role, path in (("regulation", regulation), ("npc", files["NpcParam"]),
                       ("snapshot_manifest", enemies / "manifest.json"), ("instances", enemies / "npc-instances.jsonl"),
                       ("healthbars", enemies / "boss-healthbars.jsonl")):
        if (ROOT / bound[role]["path"] != path or file_hash(path) != bound[role]["sha256"]):
            raise ValueError("enemy build input mismatch")
    location = {k.replace("\\", "/"): v for k, v in manifest["options"]["location_enemy_completion"]["sources"].items()}
    for path in (files["ItemLotParam_map"], original / LITERALS, maps / "event-awards.jsonl",
                 maps / "npc-instances.jsonl", enemies / "boss-healthbars.jsonl"):
        if location[path.relative_to(ROOT).as_posix()] != file_hash(path):
            raise ValueError("location build input mismatch")

    sha = bound["regulation"]["sha256"]
    game, shared = snapshot(maps, PROJECTIONS, sha)
    names = (*PROJECTIONS, "boss-healthbars")
    other, hashes = snapshot(enemies, names, sha)
    if game != other or any(shared[k] != hashes[k] for k in shared):
        raise ValueError("game projections differ")
    identity = {
        "regulation_sha256": sha, "game": game, "ap_revision": REVISION,
        "param_sha256": {key: file_hash(path) for key, path in files.items()},
        "manifest_sha256": {p.name: file_hash(p / "manifest.json") for p in (maps, enemies, tables, original)},
        "projection_sha256": hashes,
    }
    return (identity, local_rows(enemies, names), {k: read_param(p) for k, p in files.items()},
            {k: read_tsv(tables / f"greenfield/{k}.tsv") for k in TSVS}, literal_tables(original / LITERALS))


def totals(records: list) -> dict:
    return {
        "rows": len(records), "members": len({r["member_id"] for r in records}),
        "articles": len({r["article_id"] for r in records if r["article_id"]}),
        "invisible_rows": sum(not r["article_id"] for r in records),
        "alias_rows": sum(bool(r["article_id"]) and r["article_id"] != r["member_id"] for r in records),
        "unregistered_rows": sum(bool(r["unregistered_source_ids"]) for r in records),
        "param_rows": len({r["local_param_row_id"] for r in records}),
        "by_origin": Counter(r["acquisition_id"].split(":")[0] for r in records),
    }


def audit(release: Path) -> tuple[dict, dict]:
    if release.drive.startswith("\\\\"):
        raise ValueError("local release required")
    pins = json.loads((ROOT / "config/rag/catalog-release.json").read_bytes())["player-v5"]["eldenring"]
    with (DetailReadOnlyRepository.open_current(release / "detail") as repo,
          ReadOnlyRepository.open_current(release / "rag") as rag, closing(CatalogService(repo)) as catalog):
        manifest = pinned_manifest(repo, rag, pins)
        inputs, rows, params, tables, literals = sources(manifest)
        data = read_review_data(repo, catalog.article_for_member, regulation=inputs["regulation_sha256"],
                                game=inputs["game"], revision=REVISION,
                                snapshot_sha=inputs["manifest_sha256"]["local-game-v13"])
    sales, trades, shops = review_shops(data, params["ShopLineupParam"], params["EquipMtrlSetParam"],
                                         params["NpcParam"], rows["npc-instances"], tables)
    rewards, roots, bosses = review_rewards(
        data, literals, params["ItemLotParam_map"], params["ItemLotParam_enemy"], params["NpcParam"],
        inputs["param_sha256"]["NpcParam"], rows["npc-instances"], rows["boss-healthbars"],
        rows["event-awards"], tables["flag_lots"], rows["event-initializers"],
    )
    if len(sales) + len(rewards) + len(trades) != len(data.acquisitions) or not all((sales, rewards, trades)):
        raise ValueError("review denominator mismatch")
    identity = {"schema": "provider-audit-v1", "dataset": "eldenring", "release": pins,
                "version": manifest["options"]["detail_game_version"], "inputs": inputs}
    audit_id = digest(identity)
    summary = {
        **identity, "audit_id": audit_id, "status": "review_only", "merchant": totals(sales),
        "boss_reward": totals(rewards), "remembrance_exchange": totals(trades),
        "shops": shops, "bosses": bosses, "projection_counts": {k: len(v) for k, v in rows.items()},
    }
    records = {
        "review.jsonl": sales + rewards, "exchanges.jsonl": trades,
        "encounters.jsonl": [{"reward_flag": flag, **r} for flag, r in sorted(roots.items())],
    }
    return summary, records


def package(summary: dict, records: dict) -> dict[str, bytes]:
    files = {"summary.json": (json.dumps(summary, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()}
    for name, entries in records.items():
        files[name] = b"".join((json.dumps({"audit_id": summary["audit_id"], **row},
                                          sort_keys=True, allow_nan=False) + "\n").encode() for row in entries)
    return files


def report(run: str, files: dict[str, bytes], *, check: bool) -> None:
    if not re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", run) or Path(run).is_reserved():
        raise ValueError("invalid run")
    base = ROOT / "artifacts/rag/wiki-providers"
    folder = base / run
    if (folder.resolve() != folder or folder.is_symlink()
            or (not check and folder.exists()) or (check and not folder.is_dir())):
        raise ValueError("unsafe or missing report")
    for name in files:
        if name not in ("summary.json", "review.jsonl", "exchanges.jsonl", "encounters.jsonl"):
            raise ValueError("unexpected report file")
        require_ignored(folder / name, ROOT)
    if check:
        if ({p.name for p in folder.iterdir()} != files.keys()
                or any(p.is_symlink() or not p.is_file() or p.read_bytes() != files[p.name] for p in folder.iterdir())):
            raise ValueError("review input differs")
        return
    base.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=base, prefix=".audit-") as temp:
        stage = Path(temp) / "report"
        stage.mkdir()
        for name, payload in files.items():
            with (stage / name).open("xb") as stream:
                stream.write(payload)
        stage.rename(folder)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--release", required=True, type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--run")
    group.add_argument("--check-run")
    args = parser.parse_args(argv)
    try:
        summary, records = audit(args.release)
        if args.run is not None or args.check_run is not None:
            report(args.run if args.run is not None else args.check_run, package(summary, records),
                   check=args.check_run is not None)
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, RuntimeError, SyntaxError) as exc:
        print(json.dumps({"error": "provider_review_incomplete", "reason": type(exc).__name__}))
        return 1
    print(json.dumps({k: v for k, v in summary.items() if k not in ("inputs", "release")}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
