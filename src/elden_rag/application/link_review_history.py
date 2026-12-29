"""Replayable private opinions. These records confer no data or publication rights."""
from __future__ import annotations

from datetime import datetime, timezone
import re
import unicodedata

from elden_rag.application.link_review import ReviewError, digest
from elden_rag.retrieval.pagination import filter_hash


DRAFTS = ("supported", "disputed", "uncertain")
REVIEWS = ("confirm", "return")
SHA = re.compile("[a-f0-9]{64}")


def _check_target(target: dict, edge: str) -> None:
    if target["kind"] not in ("built_in", "ash_compatible") or not all(
        isinstance(target[key], str) and target[key].strip()
        for key in ("dataset", "release", "build", "weapon", "skill")
    ):
        raise ReviewError("无效的审核对象")
    ash = target["ash"]
    if ((target["kind"] == "ash_compatible") != bool(ash)
            or not all(SHA.fullmatch(target[key]) for key in (
                "registry_sha256", "database_sha256", "evidence_sha256",
            ))):
        raise ReviewError("无效的审核依据")
    key = filter_hash((target["dataset"], target["build"], "compatible" if ash else "default",
                       target["weapon"], target["skill"], ash))
    if edge != key or edge != target["edge"]:
        raise ReviewError("审核历史与关系编号不符")


def _actor(name: str) -> str:
    return unicodedata.normalize("NFKC", name).casefold()


def expected(target: dict, previous: dict | None) -> str:
    if not previous:
        return digest(target)
    return previous["head"] if previous["target"] == target else digest([previous["head"], target])


def event(
    target: dict, previous: dict | None, *, action: str, actor: str, reason: str,
    decision: str | None, expect: str, timestamp: str | None = None,
) -> dict:
    _check_target(target, target["edge"])
    if not actor.strip() or not reason.strip() or len(actor) > 100 or len(reason) > 4000:
        raise ReviewError("请填写审核人和理由，分别最多 100 和 4000 字")
    if any(not ch.isprintable() for ch in actor + reason):
        raise ReviewError("审核人和理由须为单行可读文本")
    if expect != expected(target, previous):
        raise ReviewError("记录或证据已变化，请重新查看后再操作")
    state = previous["state"] if previous else "new"
    if previous and target != previous["target"] and state != "withdrawn":
        raise ReviewError("上次审核依据已变化，请先核对旧历史并撤回")
    if action == "draft" and state in {"new", "draft", "returned", "withdrawn"} and decision in DRAFTS:
        if state == "draft" and _actor(actor.strip()) != _actor(previous["actor"]):
            raise ReviewError("只有原起草人可以修改待复核的草稿")
        result, verdict = "draft", decision
    elif action == "review" and previous and state == "draft" and decision in REVIEWS:
        if _actor(actor.strip()) == _actor(previous["actor"]):
            raise ReviewError("复核人须与起草人不同")
        result = "reviewed" if decision == "confirm" else "returned"
        verdict = previous["verdict"]
    elif action == "withdraw" and state in {"draft", "returned", "reviewed"} and decision is None:
        result, verdict = "withdrawn", None
    else:
        raise ReviewError("当前状态不允许此操作，已复核的意见须先撤回才能改写")
    when = datetime.now(timezone.utc).isoformat() if timestamp is None else timestamp
    if datetime.fromisoformat(when).tzinfo is None:
        raise ReviewError("时间缺少时区")
    body = {
        "schema": "local-entry-link-review-v1", "target": target, "state": result,
        "sequence": previous["sequence"] + 1 if previous else 1, "previous": expect,
        "action": action, "actor": actor.strip(), "reason": reason.strip(), "decision": decision,
        "timestamp": when, "verdict": verdict,
    }
    return {**body, "head": digest(body)}


def replay(edge: str, rows: list[dict]) -> dict | None:
    previous = None
    for row in rows:
        _check_target(row["target"], edge)
        current = event(
            row["target"], previous, action=row["action"], actor=row["actor"], reason=row["reason"],
            decision=row["decision"], expect=row["previous"], timestamp=row["timestamp"],
        )
        if digest(current) != digest(row):
            raise ReviewError("历史记录内容或顺序已变化")
        previous = current
    return previous
