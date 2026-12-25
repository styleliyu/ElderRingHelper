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
from .quest_skeletons import (
    QuestSkeletonBuild,
    QuestSkeletonBuildError,
    build_quest_skeletons,
    build_representative_quest_skeletons,
    merge_quest_reward_acquisitions,
    write_quest_skeleton_build,
    write_representative_quest_build,
)
from .quest_sources import (
    SourceValidationIssue,
    SourceValidationReport,
    validate_quest_source_manifest,
)
from .quest_script_sources import (
    LocalQuestScriptSource,
    QuestScriptAsset,
    QuestScriptProbeReport,
    probe_quest_script_sources,
)
from .quest_script_evidence import (
    ScriptEvidenceBuild,
    ScriptEvidenceIssue,
    ScriptEvidenceRecord,
    extract_script_evidence,
    load_and_extract_script_evidence,
)
from .quest_script_attribution import (
    DialogueAttributionBuild,
    DialogueAttributionIssue,
    DialogueAttributionOverride,
    QuestDialogueAttribution,
    ScriptSpeakerBinding,
    attribute_dialogue_evidence,
)
from .quest_evidence_merge import (
    QuestEvidenceMergeBuild,
    QuestEvidenceMergeError,
    QuestEvidenceMergeIssue,
    merge_quest_evidence,
    write_quest_evidence_merge,
)
from .quest_detail import (
    QuestDetailImport,
    QuestDetailImportError,
    QuestDetailImporter,
    quest_record_visibility,
)
from .projection_inputs import DetailInputs

__all__ = [
    "DetailInputs",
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
    "QuestSkeletonBuild",
    "QuestSkeletonBuildError",
    "build_quest_skeletons",
    "build_representative_quest_skeletons",
    "merge_quest_reward_acquisitions",
    "write_quest_skeleton_build",
    "write_representative_quest_build",
    "SourceValidationIssue",
    "SourceValidationReport",
    "validate_quest_source_manifest",
    "LocalQuestScriptSource",
    "QuestScriptAsset",
    "QuestScriptProbeReport",
    "probe_quest_script_sources",
    "ScriptEvidenceBuild",
    "ScriptEvidenceIssue",
    "ScriptEvidenceRecord",
    "extract_script_evidence",
    "load_and_extract_script_evidence",
    "DialogueAttributionBuild",
    "DialogueAttributionIssue",
    "DialogueAttributionOverride",
    "QuestDialogueAttribution",
    "ScriptSpeakerBinding",
    "attribute_dialogue_evidence",
    "QuestEvidenceMergeBuild",
    "QuestEvidenceMergeError",
    "QuestEvidenceMergeIssue",
    "merge_quest_evidence",
    "write_quest_evidence_merge",
    "QuestDetailImport",
    "QuestDetailImportError",
    "QuestDetailImporter",
    "quest_record_visibility",
]
