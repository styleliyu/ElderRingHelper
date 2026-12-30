"""本机装备与战技关系复核。只记录本机意见，不修改索引或授予发布权限。

在仓库根目录使用 uv run --offline --no-sync python -B scripts/review_entry_links.py。
以下命令中的 REGISTRY 指向当前十库 registry.json，EDGE 是 list 返回的完整 edge。

  list   --registry REGISTRY --dataset eldenring --kind ash_compatible --skill MEMBER_ID
  show   --registry REGISTRY --dataset eldenring --edge EDGE
  draft  --registry REGISTRY --dataset eldenring --edge EDGE --expect HEAD --actor NAME --reason TEXT --decision supported
  records --dataset eldenring --state draft
  review --registry REGISTRY --dataset eldenring --edge EDGE --expect HEAD --actor OTHER --reason TEXT --decision confirm
  history  --edge EDGE
  withdraw --edge EDGE --expect HEAD --actor NAME --reason TEXT

每次编辑、复核前重新 show，撤回前查看 history，复制相应的 head。请独立留存最后一次
写入的 head 供核对。输出含本机资料，不得放入站点或发布包。
"""
from __future__ import annotations

import argparse
from collections.abc import Callable
from contextlib import closing
from hashlib import file_digest
import json
from pathlib import Path
import sys

from elden_rag.application.catalog import CatalogService
from elden_rag.application.link_review import ReviewError, describe, digest, evidence, links
from elden_rag.application.link_review_history import DRAFTS, REVIEWS, SHA, event, expected, replay
from elden_rag.evaluation.atlas_release import read_object, regular
from elden_rag.evaluation.player_coverage import require_ignored, write_new
from elden_rag.evaluation.wiki_inventory import ROOT, Selection, selections
from elden_rag.storage import DetailReadOnlyRepository

if __package__:
    from ._private_output import staged_output
else:
    from _private_output import staged_output


STORE = ROOT / "artifacts/rag/wiki-review/entry-links"
GAMES = ("eldenring", "convergence", "the-hollow-throne")
KINDS = ("built_in", "ash_compatible")


def _journal(edge: str) -> Path:
    if not SHA.fullmatch(edge):
        raise ReviewError("请使用完整的关系编号")
    path = STORE / edge
    if path.resolve() != path or path.is_symlink():
        raise ReviewError("本机审核目录不可重定向")
    return path


def _history(edge: str) -> tuple[list[dict], dict | None]:
    folder = _journal(edge)
    rows = []
    if folder.exists():
        for number, path in enumerate(sorted(regular(folder, directory=True).iterdir()), start=1):
            if path.name != f"{number:08d}.json" or regular(path).stat().st_nlink != 1:
                raise ReviewError("历史记录存在缺号或不明文件，请核对备份")
            rows.append(read_object(path))
    return rows, replay(edge, rows)


def _save(record: dict, *, check_snapshot: Callable[[], None] | None = None) -> dict:
    edge = record["target"]["edge"]
    folder = _journal(edge)
    path = folder / f"{record['sequence']:08d}.json"
    require_ignored(path, ROOT)
    folder.mkdir(parents=True, exist_ok=True)
    regular(_journal(edge), directory=True)

    def verify() -> None:
        if check_snapshot is not None:
            check_snapshot()
        require_ignored(path, ROOT)
        rows, previous = _history(edge)
        if (len(rows) + 1 != record["sequence"]
                or expected(record["target"], previous) != record["previous"]):
            raise ReviewError("已有更新，请重新查看记录")

    try:
        # Both the store and the per-edge journal enumerate every child on replay.
        with staged_output(path, directory=STORE.parent, verify=verify) as candidate:
            write_new(candidate, record)
    except FileExistsError as exc:
        raise ReviewError("已有更新，请重新查看记录") from exc
    return record


def _records(args: argparse.Namespace) -> dict:
    """Find old decisions even after the corresponding publication disappears."""
    results = []
    if STORE.exists():
        for folder in sorted(regular(STORE, directory=True).iterdir()):
            _, last = _history(folder.name)
            if last and last["target"]["dataset"] == args.dataset and (not args.state or last["state"] == args.state):
                results.append(last)
    return {"live_evidence_checked": False, "total": len(results), "items": results}


def _registry_sha(registry: Path) -> str:
    with regular(registry.absolute()).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _selection(registry: Path, dataset: str) -> Selection:
    if dataset not in GAMES:
        raise ReviewError("仅支持本机三套游戏库")
    return next(item for item in selections(registry) if item.name == dataset)


def _list(args: argparse.Namespace, catalog: CatalogService) -> dict:
    if args.offset < 0 or not 1 <= args.limit <= 100:
        raise ReviewError("offset 不能为负，limit 范围为 1 到 100")
    for member, kinds in ((args.weapon, ("weapon", "shield")), (args.skill, ("skill",)), (args.ash, ("ash_of_war",))):
        if member is not None:
            article = catalog.article_for_member(member)
            if not article or not set(catalog.article_types[article]).intersection(kinds):
                raise ReviewError("请提供本版正确类型的完整成员编号，名称或其他库的编号不能配对")
    items = []
    total = 0
    counts = {}
    for kind in (args.kind,) if args.kind else KINDS:
        counts[kind] = 0
        for binding in links(catalog, args.dataset, kind):
            counts[kind] += 1
            if ((args.weapon and binding.weapon_id != args.weapon) or (args.skill and binding.skill_id != args.skill)
                    or (args.ash and binding.ash_id != args.ash)):
                continue
            if args.offset <= total < args.offset + args.limit:
                _, last = _history(binding.edge_id)
                items.append({**describe(catalog, binding), "last_recorded_state": last["state"] if last else None})
            total += 1
    end = args.offset + len(items)
    return {"before_filters": counts, "total": total, "next_offset": end if end < total else None, "items": items}


def _operate(args: argparse.Namespace, target: dict, previous: dict | None) -> dict:
    return event(
        target, previous, action=args.command, actor=args.actor, reason=args.reason,
        decision=getattr(args, "decision", None), expect=args.expect,
    )


def _current(args: argparse.Namespace, catalog: CatalogService, scope: dict) -> dict:
    if args.command == "list":
        return _list(args, catalog)
    matches = [item for kind in KINDS for item in links(catalog, args.dataset, kind) if item.edge_id == args.edge]
    if len(matches) != 1:
        raise ReviewError("本库当前版次无法唯一定位该关系，请重新列举")
    binding = matches[0]
    details = {
        **describe(catalog, binding), "binding": binding.model_dump(),
        "evidence": evidence(catalog.repository, binding),
    }
    target = {
        **scope, "edge": args.edge, "kind": details["kind"], "weapon": binding.weapon_id,
        "skill": binding.skill_id, "ash": binding.ash_id, "evidence_sha256": digest(details),
        "relation_ids": [row["relation_id"] for row in details["evidence"]["weapon_skill_relations"]],
        "detail_record_ids": [row["detail_record_id"] for row in details["evidence"]["detail_records"]],
    }
    _, previous = _history(args.edge)
    if args.command == "show":
        return {
            **details, "evidence_sha256": target["evidence_sha256"], "head": expected(target, previous),
            "last_record": previous, "previous_snapshot_changed": bool(previous and previous["target"] != target),
        }
    return _operate(args, target, previous)


def run(args: argparse.Namespace) -> dict:
    if args.command == "records":
        return _records(args)
    if args.command in {"history", "withdraw"}:
        rows, previous = _history(args.edge)
        if not previous:
            raise ReviewError("找不到该关系的本机审核记录")
        if args.command == "history":
            return {"edge": args.edge, "head": previous["head"], "records": rows}
        return _save(_operate(args, previous["target"], previous))

    pin = _registry_sha(args.registry)
    selected = _selection(args.registry, args.dataset)
    publication = selected.publication
    scope = {
        "dataset": args.dataset, "release": publication.identity.release, "build": selected.detail,
        "database_sha256": publication.detail_sha256, "registry_sha256": pin,
    }
    directory = selected.root / "detail"
    with DetailReadOnlyRepository.open_current(directory) as repo, closing(CatalogService(repo)) as catalog:
        rag = repo.manifest["rag_baseline"]
        if (repo.database_path != directory / selected.detail / "knowledge.sqlite3"
                or repo.public_only or repo.is_mod_guide or repo.build_id != selected.detail
                or repo.manifest["database_sha256"] != publication.detail_sha256
                or rag["build_id"] != selected.rag or rag["database_sha256"] != publication.rag_sha256):
            raise ReviewError("详情库与当前登记的发布版不符")
        result = _current(args, catalog, scope)
    writing = args.command in {"draft", "review"}

    def check_snapshot() -> None:
        if ((writing and _selection(args.registry, args.dataset) != selected) or _registry_sha(args.registry) != pin):
            raise ReviewError("操作期间登记或资料发生变化，未写入")

    if writing:
        return _save(result, check_snapshot=check_snapshot)
    check_snapshot()
    return {**scope, **result}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    records = commands.add_parser("records", help="查看历史意见列表，不核验现版资料", allow_abbrev=False)
    records.add_argument("--dataset", required=True, choices=GAMES)
    records.add_argument("--state", choices=("draft", "reviewed", "returned", "withdrawn"))
    for name in ("list", "show", "draft", "review", "history", "withdraw"):
        command = commands.add_parser(name, allow_abbrev=False)
        if name not in {"history", "withdraw"}:
            command.add_argument("--registry", required=True, type=Path)
            command.add_argument("--dataset", required=True, choices=GAMES)
        if name == "list":
            command.add_argument("--kind", choices=KINDS)
            for field in ("weapon", "skill", "ash"):
                command.add_argument("--" + field, help="精确成员编号")
            command.add_argument("--offset", type=int, default=0)
            command.add_argument("--limit", type=int, default=20)
        else:
            command.add_argument("--edge", required=True)
        if name in {"draft", "review", "withdraw"}:
            command.add_argument("--actor", required=True)
            command.add_argument("--reason", required=True)
            command.add_argument("--expect", required=True, help="最近一次 show 或 history 给出的 head")
        if name in {"draft", "review"}:
            command.add_argument("--decision", required=True, choices=DRAFTS if name == "draft" else REVIEWS)
    args = parser.parse_args(argv)
    try:
        result = run(args)
    except Exception as exc:
        message = str(exc) if isinstance(exc, ReviewError) else "请核对本机登记、只读快照、审核历史及忽略目录"
        print(json.dumps({"error": type(exc).__name__, "message": message}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps({"local_only": True, "authorization": "not_assessed", **result}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
