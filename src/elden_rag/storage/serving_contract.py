"""Generation identity and data binding for the two serving projection formats."""

from __future__ import annotations

import hashlib
import inspect
import json
from pathlib import Path
from typing import Any

from elden_rag.domain.tokenization import normalize_text
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.equipment_filtering import COLUMNS
from elden_rag.storage.overlay import expand_source_refs_json, expand_source_refs_list, merge_equipment_computed_dict
from elden_rag.storage.repository import ReadOnlyRepository


def _generation_rules() -> str:
    """Fingerprint materialization code and decoded inputs independently of query code."""
    inputs = (
        ReadOnlyRepository.iter_chunks,
        ReadOnlyRepository._decode_row,
        DetailReadOnlyRepository.iter_detail_records,
        DetailReadOnlyRepository._decode_row,
        expand_source_refs_json,
        expand_source_refs_list,
        merge_equipment_computed_dict,
        normalize_text,
    )
    generation = {
        "writer": Path(__file__).with_name("serving_builder.py").read_text(encoding="utf-8"),
        "decoders": [inspect.getsource(function) for function in inputs],
        "chunk_columns": sorted(ReadOnlyRepository._JSON_COLUMNS["chunks"]),
        "detail_columns": sorted(DetailReadOnlyRepository._JSON_COLUMNS["detail_records"]),
        "equipment_columns": list(COLUMNS.items()),
    }
    return hashlib.sha256(json.dumps(generation, separators=(",", ":")).encode("utf-8")).hexdigest()


_RULES = _generation_rules()
# Previously verified row formats remain readable. Release validation still
# requires the current generator fingerprint for all eight projections.
_COMPATIBLE_V1_RULES = (
    '64db62a2e53bc57c9ecc3be632b76192c93c36cc95ce6a5291dcdc3ff7a645ef',
    '84f4340451007c18418e2d319bcd94a7b1638e94822407681081b9b2d68a82c4',
    'aa7c90217cb33ebd9d6a76d227a02120c82e894d058a9014c03bd660962728d1',
    '9c6c542e66eddca88820b8739dc26213816dd7a575995c588500badecf5400ac',
    'b3d4af21d9fa31cfdbb9b81573c61924842270e18554fb6c5dd98de3ee94b777',
    '56a0bcc3336077b1ca2d4a42ea70f47c3d295472ec97db96891fc80ee12f24e0',
    # The initial player-v5 and earlier writers store affinity and level only in the payload.
    'f0f3d367d698aa21b003b3cdd14015492f88f9c6075cde19438ec7d7a9a30983',
    # Player-v4 has identical numeric columns, payload keys and overlay row ownership.
    '7eb3967b2c1bb4de78d3f711f3e24fb4cbb6620c0b63079e92b6e0b1a88b5e4a',
)


def _binding(repository: Any) -> dict[str, Any]:
    return {'version': 1, 'rules': _RULES, 'build_id': repository.build_id,
            'database_sha256': repository.manifest.get('database_sha256'),
            'public_only': repository.public_only}
