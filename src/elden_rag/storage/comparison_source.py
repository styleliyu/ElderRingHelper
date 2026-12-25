"""Offline, local-only comparison inputs. No materialized descriptions or inferred links."""
from __future__ import annotations

from collections.abc import Iterator

from .detail_repository import DetailReadOnlyRepository


class ComparisonSource(DetailReadOnlyRepository):
    def entity_ids(self) -> Iterator[str]:
        if self.public_only:
            raise ValueError("local source required")
        rows = self._connection.execute("SELECT entity_id FROM entities WHERE build_id=?", (self.build_id,))
        for (entity_id,) in rows:
            yield entity_id

    def hints(self) -> Iterator[tuple[str, str, str]]:
        if self.public_only or not self._table_exists("entry_enrichments"):
            return
        for entity, section, visibility in self._connection.execute(
            """SELECT entity_id,section_json,visibility FROM entry_enrichments
               WHERE build_id=? AND kind='dataset_diff' ORDER BY entity_id""", (self.build_id,),
        ):
            yield entity, section, visibility
