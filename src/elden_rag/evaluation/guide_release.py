"""Private, independently pinned expectations for optional guide releases."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from elden_rag.domain.dataset import Digest, Publication
from elden_rag.domain.guide import guide_id
from elden_rag.domain.p0 import StrictModel
from elden_rag.ingest.mod_guide import Text
from elden_rag.ingest.review_input import parse_review


class GuideBinding(StrictModel):
    publication: Publication
    total: int = Field(gt=0)
    label: Text
    entity_id: str = Field(pattern=r"^er:[a-z_]+:[a-z0-9-]+$")
    query: Text
    rag_build_id: str = Field(pattern=r"^p1-[a-f0-9]{16}$")
    detail_build_id: str = Field(pattern=r"^p5-[a-f0-9]{16}$")

    @model_validator(mode="after")
    def check_scope(self) -> GuideBinding:
        release = self.publication
        dataset = guide_id(release.identity.dataset)
        if release.baseline or release.scope != "excerpt" or release.languages != ("zh-CN", "en"):
            raise ValueError("expected an independent bilingual guide")
        if not self.entity_id.split(":", 2)[2].startswith(dataset + "-"):
            raise ValueError("probe does not belong to this guide")
        return self

    def expectation(self) -> dict:
        return {
            "rag": [self.rag_build_id, self.publication.rag_sha256],
            "detail": [self.detail_build_id, self.publication.detail_sha256],
            "total": self.total, "entity_id": self.entity_id, "query": self.query,
            "publication": self.publication.model_dump(mode="json"), "label": self.label,
        }


class GuidePin(GuideBinding):
    format: Literal["mod-guide-pin-v1"]
    report_sha256: Digest
    transfer_sha256: Digest


def guide_expectations(pins: tuple[Path, ...]) -> dict[str, dict]:
    expected: dict[str, dict] = {}
    for path in pins:
        pin = parse_review(path.read_bytes(), GuidePin, "guide release pin")
        dataset = pin.publication.identity.dataset
        if dataset in expected:
            raise ValueError("duplicate guide release pin")
        expected[dataset] = pin.expectation()
    return expected
