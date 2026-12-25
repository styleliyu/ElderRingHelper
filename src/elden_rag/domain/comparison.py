"""Public comparison vocabulary. New configurations require a reviewed unit and context."""
from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from .dataset import Digest, Publication, Slot
from .p0 import StrictModel


_UNITS = {
    "weight": "weight",
    "fp_cost": "fp",
    "stamina_cost": "stamina",
    **{f"requirements.{key}": "attribute_points"
       for key in ("strength", "dexterity", "intelligence", "faith", "arcane")},
}


class ComparisonScope(StrictModel):
    schema_version: Literal[1]
    base: Publication
    mods: tuple[Publication, ...] = Field(min_length=1)
    slots: tuple[Slot, ...] = ()

    @model_validator(mode="after")
    def check_scope(self) -> ComparisonScope:
        if self.base.identity.dataset != "eldenring" or any(m.baseline != self.base.identity for m in self.mods):
            raise ValueError("comparison requires an exact original release")
        if len({m.identity.dataset for m in self.mods}) != len(self.mods):
            raise ValueError("duplicate active mod")
        if len(set(self.slots)) != len(self.slots):
            raise ValueError("duplicate comparison slot")
        for slot in self.slots:
            if (_UNITS.get(slot.field) != slot.unit or slot.route is not None or slot.form != "base"
                    or slot.affinity != "standard" or slot.level != 0 or slot.context != "shared"):
                raise ValueError("unapproved comparison slot")
        return self


class ComparisonManifest(ComparisonScope):
    database_sha256: Digest
    review_sha256: Digest
