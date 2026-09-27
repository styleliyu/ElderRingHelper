"""Local P10 observation drafts. Drafts never imply a completed trial."""

from __future__ import annotations

from datetime import date
import hashlib
import json
from pathlib import Path, PureWindowsPath
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from elden_rag.evaluation.trial_records import (
    Identifier, SHA256, Text, TrialValidationError, _check_sensitive,
)


class DraftModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Attachment(DraftModel):
    attachment_id: Identifier
    status: Literal["archived", "attachment_only"]
    feedback_ids: list[Identifier]
    path: Text | None
    sha256: SHA256 | None
    provenance: Text

    @model_validator(mode="after")
    def require_archive(self) -> Attachment:
        archived = self.status == "archived"
        if archived != (self.path is not None and self.sha256 is not None):
            raise ValueError("archived attachment requires file and hash")
        if not archived and (self.path is not None or self.sha256 is not None):
            raise ValueError("unavailable attachment cannot claim file or hash")
        return self


class FeedbackObservation(DraftModel):
    schema_version: Literal[1]
    feedback_id: Identifier
    session_id: Identifier
    source_kind: Literal["self_trial", "participant_trial"]
    prompt_mode: Literal["spontaneous", "task_guided"]
    source_reference: Text
    statement_kind: Literal["verbatim", "document_summary"]
    statement: Text
    task_goal: Text
    kind: Literal["observed_issue", "feature_request", "mixed"]
    query: Text | None
    entry_id: Text | None
    runtime_version: dict[str, Text] | None
    observed_outcome: Literal["solved", "partly_solved", "not_solved", "uncertain"] | None
    occurred_on: str | None
    received_on: str
    time_basis: Text
    attachment_ids: list[Identifier]
    split: Literal["dev", "regression"]
    expectation_review: Literal["pending", "human_confirmed"]
    local_use: Literal["authorized"]
    remote_use: Literal["not_authorized"]
    publication: Literal["not_authorized"]

    @model_validator(mode="after")
    def preserve_unknowns(self) -> FeedbackObservation:
        date.fromisoformat(self.received_on)
        if self.occurred_on is not None:
            date.fromisoformat(self.occurred_on)
        if self.kind == "feature_request" and self.observed_outcome is not None:
            raise ValueError("feature request is not a trial outcome")
        return self


def local_file(root: Path, reference: str) -> Path:
    """Resolve an existing local asset without drive, UNC or symlink escape."""
    root = root.resolve()
    windows = PureWindowsPath(reference)
    if windows.drive or windows.root or ":" in reference:
        raise TrialValidationError("asset reference must be relative")
    try:
        target = (root / reference.replace("\\", "/")).resolve(strict=True)
    except (OSError, RuntimeError):
        raise TrialValidationError("asset is not readable") from None
    if not target.is_relative_to(root) or not target.is_file():
        raise TrialValidationError("asset outside local root")
    return target


def validate_observations(path: Path, *, root: Path) -> tuple[list[FeedbackObservation], list[Attachment]]:
    """Read a session archive, checking references and bytes without rewriting it."""
    try:
        if not path.resolve().is_relative_to(root.resolve()):
            raise TrialValidationError("archive outside local root")
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        _check_sensitive(raw)
        if set(raw) != {"schema_version", "observations", "attachments"} or raw["schema_version"] != 1:
            raise ValueError("invalid session schema")
        observations = [FeedbackObservation.model_validate(row) for row in raw["observations"]]
        attachments = [Attachment.model_validate(row) for row in raw["attachments"]]
        ids = {row.feedback_id for row in observations}
        assets = {row.attachment_id: row for row in attachments}
        if len(ids) != len(observations) or len(assets) != len(attachments):
            raise ValueError("duplicate IDs")
        for row in observations:
            if len(set(row.attachment_ids)) != len(row.attachment_ids):
                raise ValueError("duplicate attachment reference")
            for reference in row.attachment_ids:
                if reference not in assets or row.feedback_id not in assets[reference].feedback_ids:
                    raise ValueError("unbound attachment")
        for asset in attachments:
            if not set(asset.feedback_ids) <= ids:
                raise ValueError("unknown feedback reference")
            if any(asset.attachment_id not in row.attachment_ids for row in observations if row.feedback_id in asset.feedback_ids):
                raise ValueError("asymmetric attachment reference")
            if asset.status == "archived":
                content = local_file(root, asset.path).read_bytes()
                if hashlib.sha256(content).hexdigest() != asset.sha256:
                    raise ValueError("attachment hash mismatch")
        return observations, attachments
    except TrialValidationError:
        raise
    except (OSError, ValueError, TypeError, KeyError):
        raise TrialValidationError("invalid observation archive or attachment") from None
