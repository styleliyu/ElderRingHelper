"""Bind the replaceable slot to one actual shield row, without weapon damage calculations."""
from __future__ import annotations

from dataclasses import replace

from elden_rag.storage import weapon_ashes, weapon_effects as vanilla
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.weapon_matrix import AFFINITIES, read_matrix_sources


class ShieldAshReader(vanilla.WeaponEffectReader):
    def read_shield(
        self, repository: DetailReadOnlyRepository, member: str, affinity: str, level: int,
    ) -> vanilla.WeaponEffectPoint | None:
        try:
            if (not vanilla._valid_members((member,)) or affinity not in AFFINITIES
                    or type(level) is not int or not 0 <= level <= 25 or not vanilla._approved(repository)):
                return None
            mount = vanilla._mount(repository)
            matrix = read_matrix_sources(repository, (member,), shield=True)
            if not matrix or matrix.game_version != "1.17.1":
                return None
            selected, = (p for p in matrix.points if p.affinity == affinity and p.level == level)
            if selected.member_id != member or selected.state != "recorded":
                return None
            files, rows = self._table()
            point = vanilla._point(rows, member, affinity, level, selected.sources)
            if (not point or rows[point.parameter_id].get("wepType") not in (65, 67, 69, 90)
                    or not weapon_ashes.stable_slot(point, matrix, level, rows)
                    or files != tuple(vanilla._identity(path) for path in self._files)
                    or mount != vanilla._mount(repository) or not vanilla._approved(repository)):
                return None
            return replace(point, _ash_proof=(mount, files, point))
        except vanilla._INVALID:
            return None
