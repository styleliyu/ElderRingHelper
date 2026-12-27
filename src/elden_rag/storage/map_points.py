"""Pinned local map projections and their independent per-target review ledger."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BeforeValidator, Field

from elden_rag.domain.dataset import Digest
from elden_rag.domain.p0 import StrictModel


_SAFE_INT = 2**53 - 1
_MAX_BYTES = 16 * 1024 * 1024


def _identifier(value: str) -> str:
    if value.casefold() in {"unknown", "none", "null", "unmapped"}:
        raise ValueError("missing map identifier")
    return value


def _yes(value: Any) -> bool:
    if value is not True:
        raise ValueError("explicit permission required")
    return True


Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9._:-]{1,192}$"), AfterValidator(_identifier)]
ItemId = Annotated[str, Field(pattern=r"^er:(weapon|goods|protector|accessory|gem):[A-Za-z0-9._:-]{1,160}$")]
Granted = Annotated[Literal[True], BeforeValidator(_yes)]
Dimension = Annotated[int, Field(gt=0, le=_SAFE_INT)]
Coordinate = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class SpatialScope(StrictModel):
    dataset_id: Literal["eldenring"]
    build_id: Identifier
    frame_id: Identifier
    map_id: Identifier
    map_layer: Literal["lands_between", "underground", "realm_of_shadow"]
    floor: int = Field(ge=-_SAFE_INT, le=_SAFE_INT)

    @property
    def key(self) -> tuple:
        return self.dataset_id, self.build_id, self.frame_id, self.map_id, self.map_layer, self.floor


class SpatialSpace(SpatialScope):
    width: Dimension
    height: Dimension


class SpatialTarget(SpatialScope):
    marker_id: Identifier
    entity_id: ItemId
    member_id: ItemId
    route_id: Digest
    acquisition_id: Identifier
    method: Literal["pickup", "chest"]
    x: Coordinate
    y: Coordinate


class PointMarker(SpatialTarget):
    role: Literal["target"]
    precision: Literal["exact"]
    verification: Literal["verified"]


class PointApproval(SpatialTarget):
    review_id: Identifier
    authorization_id: Identifier
    independent: Granted
    decision: Literal["approved"]
    display_allowed: Granted


class _Sheet(StrictModel):
    space: SpatialSpace
    projection_sha256: Digest


class MarkerSheet(_Sheet):
    markers: tuple[PointMarker, ...] = Field(min_length=1)


class ReviewSheet(_Sheet):
    approvals: tuple[PointApproval, ...] = Field(min_length=1)


class _Header(StrictModel):
    dataset_id: Literal["eldenring"]
    game_version: Literal["1.17.1"]
    build_id: Identifier
    detail_sha256: Digest
    revision: Identifier
    authorized_by: Identifier
    display_allowed: Granted


class PointManifest(_Header):
    schema_version: Literal["map-points-v1"]
    prepared_by: Identifier
    sheets: tuple[MarkerSheet, ...] = Field(min_length=1)


class PointReview(_Header):
    schema_version: Literal["map-point-review-v1"]
    points_sha256: Digest
    reviewed_by: Identifier
    sheets: tuple[ReviewSheet, ...] = Field(min_length=1)


@dataclass(frozen=True, slots=True)
class ReviewedPoint:
    space: SpatialSpace
    marker: PointMarker
    approval: PointApproval


def _unique(pairs: list[tuple[str, Any]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate map field")
    return result


def _file(path: Path, digest: str) -> bytes:
    if (not path.is_absolute() or path.drive.startswith("\\\\") or ".." in path.parts
            or path.is_symlink() or path.resolve(strict=True) != path or not path.is_file()):
        raise ValueError("expected local map file")
    with path.open("rb") as stream:
        info = os.fstat(stream.fileno())
        if not 0 < info.st_size <= _MAX_BYTES:
            raise ValueError("invalid map size")
        raw = stream.read(info.st_size + 1)
    if (len(raw) != info.st_size or not os.path.samestat(info, path.stat())
            or sha256(raw).hexdigest() != digest):
        raise ValueError("map content changed")
    return raw


@dataclass(frozen=True, slots=True)
class PointFiles:
    points: Path
    points_sha256: str
    review: Path
    review_sha256: str

    def read(self) -> tuple[bytes, bytes]:
        if (self.points == self.review or self.points_sha256 == self.review_sha256
                or not all(re.fullmatch("[0-9a-f]{64}", pin) for pin in (self.points_sha256, self.review_sha256))):
            raise ValueError("two independent map pins required")
        points = _file(self.points, self.points_sha256)
        review = _file(self.review, self.review_sha256)
        if self.points.samefile(self.review):
            raise ValueError("shared map files")
        return points, review


def verified_points(points: bytes, review: bytes, *, build_id: str, detail_sha256: str) -> tuple[ReviewedPoint, ...]:
    # The typed JSON reader accepts tuple arrays but would silently overwrite repeated keys.
    for raw in (points, review):
        json.loads(raw, object_pairs_hook=_unique)
    source = PointManifest.model_validate_json(points, strict=True)
    ledger = PointReview.model_validate_json(review, strict=True)
    contributors = {source.prepared_by.casefold(), source.authorized_by.casefold()}
    reviewers = {ledger.reviewed_by.casefold(), ledger.authorized_by.casefold()}
    if (contributors & reviewers or ledger.points_sha256 != sha256(points).hexdigest()
            or ledger.revision != source.revision or any(
                doc.build_id != build_id or doc.detail_sha256 != detail_sha256 for doc in (source, ledger))):
        raise ValueError("stale or non-independent map review")
    by_sheet = {sheet.space.key: sheet for sheet in ledger.sheets}
    if len(by_sheet) != len(ledger.sheets) or len(source.sheets) != len(by_sheet):
        raise ValueError("ambiguous map sheet")
    seen = set()
    rows = []
    for sheet in source.sheets:
        space = sheet.space
        decision = by_sheet.pop(space.key, None)
        if (space.build_id != build_id or not decision or decision.space != space
                or sheet.projection_sha256 != decision.projection_sha256):
            raise ValueError("map projection mismatch")
        approvals = {row.marker_id: row for row in decision.approvals}
        if len(approvals) != len(decision.approvals) or len(sheet.markers) != len(approvals):
            raise ValueError("ambiguous point approval")
        for marker in sheet.markers:
            approval = approvals.pop(marker.marker_id, None)
            if (not approval or marker.marker_id in seen or marker.key != space.key
                    or marker.x >= space.width or marker.y >= space.height
                    or any(getattr(marker, k) != getattr(approval, k) for k in SpatialTarget.model_fields)):
                raise ValueError("unbound map point")
            seen.add(marker.marker_id)
            rows.append(ReviewedPoint(space, marker, approval))
    return tuple(rows)
