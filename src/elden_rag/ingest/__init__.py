"""Read-only ingestion boundary for P0 knowledge data."""

from .manifest import ImportReport, InputManifest
from .p0_adapter import ImportValidationError, P0Adapter, P0Snapshot
from .entity_linking import (
    EntityLinkBuild,
    EntityLinker,
    LinkDiagnostic,
    LinkQualityReport,
    write_link_build,
)
from .relation_candidates import (
    RelationCandidate,
    RelationCandidateBuild,
    RelationCandidateReview,
    build_relation_candidates,
    write_relation_candidates,
)
from .detail_mechanics import (
    DetailMechanicsImporter,
    DetailParamImportError,
    DetailParamImporter,
    PARAM_IMPORT_WHITELIST,
    PARAM_TABLE_ORDER,
    ParamImporter,
    load_detail_mechanics,
)
from .recipes import (
    CraftingImporter,
    RecipeImportError,
    RecipeImporter,
    RecipeManifestImporter,
    load_recipes,
)
from .structured_data import (
    STRUCTURED_FIELD_WHITELIST,
    STRUCTURED_TABLE_ORDER,
    StructuredDataImportError,
    StructuredDataImporter,
    buddy_group_id,
)

__all__ = [
    "ImportReport",
    "ImportValidationError",
    "InputManifest",
    "P0Adapter",
    "P0Snapshot",
    "EntityLinkBuild",
    "EntityLinker",
    "LinkDiagnostic",
    "LinkQualityReport",
    "RelationCandidate",
    "RelationCandidateBuild",
    "RelationCandidateReview",
    "build_relation_candidates",
    "write_link_build",
    "write_relation_candidates",
    "DetailMechanicsImporter",
    "DetailParamImportError",
    "DetailParamImporter",
    "PARAM_IMPORT_WHITELIST",
    "PARAM_TABLE_ORDER",
    "ParamImporter",
    "load_detail_mechanics",
    "CraftingImporter",
    "RecipeImportError",
    "RecipeImporter",
    "RecipeManifestImporter",
    "load_recipes",
    "STRUCTURED_FIELD_WHITELIST",
    "STRUCTURED_TABLE_ORDER",
    "StructuredDataImportError",
    "StructuredDataImporter",
    "buddy_group_id",
]
