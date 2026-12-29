"""Common read-only checks for private Wiki evaluation batches."""
from __future__ import annotations

import argparse
from collections.abc import Callable
from hashlib import file_digest, sha256
import json
from pathlib import Path, PureWindowsPath
import re
from typing import Literal, NoReturn
from unicodedata import normalize

from elden_rag.domain.dataset import Digest, Release
from elden_rag.domain.p0 import StrictModel
from elden_rag.evaluation.atlas_release import CURRENT_ATLAS, regular
from elden_rag.ingest.mod_guide import Text
from elden_rag.ingest.review_input import placeholder


# Some fillers and variation selectors are printable, even alphanumeric.
FILLERS = re.compile(
    r"[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180d\u180f\u2800\u3164\ufe00-\ufe0f\uffa0\U000e0100-\U000e01ef]"
)


class Source(StrictModel):
    kind: Text
    permission: Text
    reviewer: Text
    proof_sha256: Digest
    exposure: Text


class Blocked(ValueError):
    """Only fixed, non-sensitive reason codes may reach stdout."""


def _private_file(path: Path) -> Path:
    path = regular(path)
    if path.stat().st_nlink > 1:
        raise Blocked("linked_input")
    return path


def pinned_manifest(parent: Path, batch: str, pin: str | None) -> tuple[Path, bytes]:
    if not re.fullmatch("[a-z0-9][a-z0-9-]{0,63}", batch) or PureWindowsPath(batch).is_reserved():
        raise Blocked("invalid_batch")
    root = regular(parent / batch, directory=True)
    if not pin or not re.fullmatch("[a-f0-9]{64}", pin):
        raise Blocked("missing_or_invalid_pin")
    raw = _private_file(root / "manifest.json").read_bytes()
    if sha256(raw).hexdigest() != pin:
        raise Blocked("manifest_digest_mismatch")
    return root, raw


def review_sources(
    identity: Release, prior_reviewer: str, sources: dict[str, Source], *,
    kind: Literal["game_capture", "player_query"],
) -> set[str]:
    release = CURRENT_ATLAS.get(identity.dataset)
    if release is None or release[0] != identity.release:
        raise Blocked("wrong_release")
    for name in [prior_reviewer, *(s.reviewer for s in sources.values())]:
        visible = FILLERS.sub("", name)
        normalized = normalize("NFKC", visible).strip()
        if (name.strip() != name or not name.isprintable() or not any(c.isalnum() for c in visible)
                or placeholder(normalized) or normalized.casefold() in {"tbd", "未审核"}):
            raise Blocked("missing_review")
    for source in sources.values():
        if source.kind != kind:
            raise Blocked("unsupported_source")
        if source.permission != "approved_local_evaluation":
            raise Blocked("unapproved_permission")
        if source.exposure != "unseen":
            raise Blocked("exposed_group" if kind == "game_capture" else "exposed_session")
    return {source.proof_sha256 for source in sources.values()}


def artifact(root: Path, digest: str, suffix: str, kind: Literal["image", "origin", "permission", "annotation"]) -> Path:
    try:
        path = _private_file(root / f"{digest}.{suffix}")
    except FileNotFoundError:
        raise Blocked(f"missing_{kind}") from None
    if not path.stat().st_size:
        raise Blocked(f"empty_{kind}")
    with path.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != digest:
            raise Blocked(f"{kind}_digest_mismatch")
    return path


def check_permissions(root: Path, proofs: set[str]) -> None:
    for proof in proofs:
        path = artifact(root, proof, "proof", "permission")
        # Binary evidence need not be UTF-8. Blank UTF-8 text is insufficient.
        with path.open("r", encoding="utf-8-sig", errors="replace") as stream:
            if not any(block.strip() for block in iter(lambda: stream.read(8192), "")):
                raise Blocked("empty_permission")


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise Blocked("invalid_arguments")


def run_cli(
    preflight: Callable[[str, str | None], dict[str, int]], description: str | None, argv: list[str] | None,
) -> int:
    parser = _Parser(description=description, allow_abbrev=False)
    parser.add_argument("--batch", default="candidate")
    parser.add_argument("--manifest-sha256")
    report = {"precheck": "blocked", "independent_evaluation": "incomplete"}
    try:
        args = parser.parse_args(argv)
        counts = preflight(args.batch, args.manifest_sha256)
    except Blocked as exc:
        report["reason"] = str(exc)
    except FileNotFoundError:
        report["reason"] = "missing_batch_or_file"
    except (OSError, ValueError, KeyError, TypeError, RecursionError, RuntimeError):
        report["reason"] = "invalid_manifest_or_file"
    else:
        print(json.dumps({**report, **counts, "precheck": "checked"}))
        return 0
    print(json.dumps(report))
    return 1
