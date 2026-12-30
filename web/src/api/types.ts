export type ServiceProfile = "local-full";
export type { QuestPlaces, QuestItemMention } from "./quest-places";

export interface ImageResource { url: string; width: number; height: number }
export interface ModItemFact {
  label_zh: string;
  label_en: string;
  value_zh: string;
  value_en: string;
}
export interface ModItemPreview {
  matched_fact?: ModItemFact;
  source_version?: ModItemFact;
  summary_zh: string;
  summary_en: string;
  facts: ModItemFact[];
}
export interface ModItem extends ModItemPreview {
  acquisition_evidence?: { method: string; evidence_zh: string; evidence_en: string }[];
  acquisition_types?: string[];
  sources: { url: string; revision: string; locator: string }[];
  image_url?: string | null;
}
export interface EntryImageVariant { label: string; thumbnail: ImageResource; detail: ImageResource }
export interface EntryImage {
  thumbnail: ImageResource;
  detail: ImageResource;
  alternatives?: EntryImageVariant[];
}

export interface EntrySummaryItem {
  mod_item?: ModItemPreview | null;
  is_dlc?: boolean | null;
  entity_id: string;
  entity_type: string;
  subcategory?: string | null;
  name_zh?: string | null;
  name_en?: string | null;
  image?: EntryImage | null;
}

export interface EntrySummaryResponse {
  schema_version: "entry-summary-v1";
  dataset_id: string;
  build_id: string;
  items: EntrySummaryItem[];
  missing_ids: string[];
}

export interface ApiEnvelope {
  schema_version: string;
  build_id: string | null;
  profile?: ServiceProfile | null;
  status: string;
}

export interface HealthResponse extends ApiEnvelope {
  status: "ready" | "not_ready";
}

export interface ScopeCapability {
  supported: boolean;
  status: "supported" | "unsupported";
  supported_scopes: ("all" | "base" | "dlc")[];
  coverage_ratio?: number;
  total_entities?: number;
  known_entities?: number;
  base_entities?: number;
  dlc_entities?: number;
  unknown_entities?: number;
  reason?: string | null;
  message_zh?: string | null;
  message_en?: string | null;
}

export interface DatasetCapabilities {
  entry_links?: boolean;
  guide_mentions?: boolean;
  provided_items?: boolean;
  quest_rewards?: boolean;
  quest_places?: boolean;
  weapon_matrix?: boolean;
  map_routes?: boolean;
  map_markers?: boolean;
  wiki_topics?: boolean;
  reading_collections?: boolean;
  dataset_comparison?: boolean;
  mod_replacements?: boolean;
  visual_search?: boolean;
  similar_icons?: boolean;
  icon_search?: boolean;
  batch_icon_build?: string;
  indexed_icon_sources?: string[];
  hybrid?: boolean;
  catalog?: boolean;
  catalog_names_only?: boolean;
  detail?: boolean;
  content_scope?: ScopeCapability;
}

export interface CatalogSummary {
  total: number;
  illustrated: number;
  category_counts: Record<string, number>;
  type_counts: Record<string, number>;
  numeric_fields: Record<string, string[]>;
  mod_diff_applicable: boolean;
  facets: Record<string, { value: string; count: number; label?: string }[]>;
  category_labels: Record<string, string>;
}

export interface DatasetChoice {
  catalog_summary?: CatalogSummary;
  mod_collection?: {
    items: number; illustrated: number; with_facts: number;
    with_acquisition?: number; with_stats?: number; shop_ingredients?: string[];
  };
  id: string;
  label: string;
  label_en?: string;
  version?: string | null;
  release?: { game: string; dataset: string; release: string };
  scope?: "snapshot" | "overlay" | "excerpt";
  api_prefix?: string;
  available: boolean;
  capabilities?: DatasetCapabilities;
}

export interface EntrySuggestions {
  items: {
    dataset: string;
    id: string;
    name: string;
    name_en?: string | null;
    type: string;
    hint?: string | null;
    hint_en?: string | null;
    image?: EntryImage | null;
  }[];
  unavailable: string[];
}

export interface DatasetComparisonEntry {
  dataset_id: string;
  release: string;
  entity_id: string;
  name: string;
  name_en: string | null;
}

type ComparedState = "known" | "absent" | "unknown" | "na" | "uncollected" | null;
type ComparedValue = number | string | boolean | null;

export interface DatasetComparisonField {
  slot: {
    field: string;
    form: string;
    affinity: string;
    level: number;
    context: "shared" | "pve" | "pvp";
    unit: string;
    route: string | null;
  };
  comparison: "modified" | "equal" | "inherited" | "uncompared";
  original_state: ComparedState;
  target_state: ComparedState;
  original_value: ComparedValue;
  target_value: ComparedValue;
}

export type DatasetComparisonItem = {
  original: DatasetComparisonEntry;
  fields: DatasetComparisonField[];
} & (
  | { status: "matched"; target: DatasetComparisonEntry }
  | { status: "removed"; target: {
    dataset_id: string; release: string; entity_id: null; name: null; name_en: null;
  } }
);

export interface DatasetComparisonResponse {
  dataset_id: string;
  entity_id: string;
  items: DatasetComparisonItem[];
}

export type SkillLinkKind = "built_in" | "ash_compatible";
export type LinkDirection = "in" | "out";

export interface SkillLinkItem {
  id: string;
  name: string;
  name_en: string | null;
  entity_type: "weapon" | "shield" | "skill";
  weapon_type: number | null;
  bindings: {
    edge_id: string;
    weapon_id: string;
    skill_id: string;
    ash_id: string | null;
    replaceable: boolean;
    replacement_basis: "slot" | "infusion_enabled";
    weapon_type: number | null;
    slot_role: "default_active" | "compatible_candidate";
    source_kind: "equipment_binding";
  }[];
}

export interface EntryLinks {
  dataset_id: string;
  entity_id: string;
  build_id: string;
  kind: SkillLinkKind;
  direction: LinkDirection;
  availability: "available" | "empty" | "no_data" | "not_applicable";
  total: number;
  items: SkillLinkItem[];
  next_cursor: string | null;
  weapon_types: number[];
  ash_ids?: string[];
}

export interface IntegrationCapabilities {
  quest_player_enabled?: boolean;
  rest: boolean;
  detail: boolean;
  ui_enabled: boolean;
  ui_available: boolean;
  mcp_enabled: boolean;
  mcp_http: boolean;
  mcp_stdio: boolean;
  random_entry?: boolean;
  entry_feedback?: boolean;
  site_feedback?: boolean;
  content_scope_supported?: boolean;
  content_scope?: ScopeCapability | null;
}

export interface SiteFeedbackBody {
  schema_version: 1;
  feedback_type: "site";
  category: "problem" | "suggestion" | "data";
  content: string;
  reference_urls: string[];
}

export interface DiagnosticsResponse extends ApiEnvelope {
  status: "ready" | "not_ready";
  profile?: ServiceProfile | null;
  retrieval: Record<string, unknown>;
  answering: Record<string, unknown>;
  detail?: Record<string, unknown>;
  capabilities: IntegrationCapabilities;
}

export interface AnsweringSettingsResponse {
  provider: "deepseek";
  display_name: string;
  base_url: string;
  models: string[];
  selected_model: string;
  configured: boolean;
  source: "session" | "startup" | "none";
  active_provider?: string | null;
  active_model?: string | null;
  session_only: boolean;
  local_only: boolean;
  search_ready: boolean;
  recovery_commands: string[];
  session_status: "active" | "missing" | "idle_expired" | "absolute_expired";
}

export interface AnsweringSettingsTestResponse {
  provider: "deepseek";
  model: string;
  status: "reachable" | "unavailable";
  message: string;
}

export interface AnsweringSettingsUpdate {
  provider: "deepseek";
  model: "deepseek-flash" | "deepseek-v4-pro";
  credential: string;
  allow_local_text: true;
}

export interface AnswerRequest {
  query: string;
  timeout_seconds?: number;
}

export interface AnswerClaim {
  claim_id: string;
  text: string;
  evidence_ids: string[];
  confidence: "supported" | "qualified" | "uncertain";
}

export interface AnswerEvidence {
  evidence_id: string;
  entity_id?: string | null;
  entity_ids?: string[];
  chunk_id?: string | null;
  build_id?: string | null;
  evidence_type: string;
  evidence_kind?: string | null;
  text?: string | null;
  structured_fact?: Record<string, unknown> | null;
  source_refs: SourceReference[];
}

interface CitationTarget {
  dataset_id: string;
  build_id: string;
  entity_id: string;
  chunk_id: string | null;
}

export interface AnswerError {
  category: string;
  message: string;
  retryable: boolean;
  stage?: string;
}

export interface AnswerResponse {
  schema_version: number;
  build_id: string;
  query: string;
  status: "ok" | "no_evidence" | "insufficient_evidence" | "refused" | "provider_error" | "retrieval_error";
  answer?: string | null;
  evidence: AnswerEvidence[];
  claims: AnswerClaim[];
  retrieval_diagnostics?: {
    dataset_id?: string;
    citation_targets?: Record<string, CitationTarget>;
  };
  confidence: "supported" | "qualified" | "uncertain";
  model?: {
    provider_id: string;
    model_id: string;
    protocol_version: string;
    revision?: string | null;
  } | null;
  error?: AnswerError | null;
  fallback?: Record<string, unknown> | null;
}

export interface SearchRequest {
  query: string;
  entity_types?: string[];
  content_scope?: "all" | "base" | "dlc";
  strict_scope?: boolean;
  stat_context?: "any" | "default_pve" | "shared" | "pve" | "pvp";
  limit?: number;
  limit_per_group?: number;
  require_all_terms?: boolean;
  filters?: Record<string, string | number | null | undefined>;
  cursor?: string | null;
  automatic_conditions?: boolean;
  ignored_conditions?: string[];
  retain_results?: boolean;
  include_facets?: boolean;
  catalog_filters?: {
    illustrated?: boolean;
    guide_roles?: string[];
    numeric_conditions?: NumericCondition[];
    subcategories?: string[];
    armor_slots?: string[];
    place_regions?: string[];
    weapon_types?: string[];
    effects?: string[];
    effect_match?: "any" | "all";
    regions?: string[];
    acquisition_types?: string[];
    factions?: string[];
    mod_diff?: "all" | "changed" | "added" | "modified" | "unchanged" | "partial";
  };
}

export interface NumericCondition {
  field: string;
  operator: "gt" | "lt" | "eq" | "between";
  value: number;
  upper?: number;
}

export interface SourceReference {
  publicly_releasable?: boolean;
  source_type?: string;
  source_kind?: string;
  license?: string;
  [key: string]: unknown;
}

export interface SearchEvidence {
  evidence_id: string;
  evidence_type: string;
  evidence_kind?: string | null;
  text?: string | null;
  structured_fact?: Record<string, unknown> | null;
  source_refs: SourceReference[];
  strength?: string | null;
  publicly_releasable?: boolean | null;
}

export interface EquipmentHint {
  weapon_type?: number | null;
  weight?: number | null;
  attack_power?: Record<string, number> | null;
  status_buildup?: Record<string, number> | null;
}

export interface SameNameConfiguration {
  entity_id: string;
  name: string;
  hint: EquipmentHint;
  stat?: DetailStat | null;
}

export interface MatchedConfiguration {
  entity_id?: string;
  context?: string;
  affinity?: string | null;
  form_affinity?: string | null;
  upgrade_level?: number | null;
  entity_name?: string;
  branches?: number[];
  values?: Record<string, unknown>;
  is_max_upgrade?: boolean;
  scaling_grades?: Record<string, string>;
}

export interface PlayerSearchResult {
  place_variants?: EntryDetailResponse["place_variants"];
  intent_section?: "acquisition" | "questline" | "relationship_summary" | "geography";
  intent_relation?: { relationship_id: string; build_id: string };
  intent_quest_stage?: { stage_id: string; display_order: number };
  mod_item?: ModItemPreview;
  same_name_hint?: string | null;
  disambiguation_hint?: string | null;
  disambiguation_hint_en?: string | null;
  matching_configurations?: MatchedConfiguration[];
  name_en?: string | null;
  article_entity_id?: string | null;
  article_name?: string | null;
  equipment_hint?: EquipmentHint | null;
  image?: EntryImage | null;
  group_id: string;
  entity_id: string;
  entity_type: string;
  display_name: string;
  hit_channels?: string[];
  mod_diff?: "unchanged" | "modified" | "added" | "partial" | null;
}

export interface SearchResult extends PlayerSearchResult {
  preview?: { text: string; evidence_ids: string[]; kind: "description" | "effect" | "context" } | null;
  score: number;
  channels: string[];
  matched_fields: string[];
  reasons: string[];
  variants: Record<string, unknown>[];
  evidence: SearchEvidence[];
  canonical_key?: string | null;
  source_refs?: SourceReference[];
}

export interface SearchGroup<T extends PlayerSearchResult = SearchResult> {
  name: string;
  total: number;
  results: T[];
}

export interface SearchQuestion {
  bindings?: Record<string, ("default_skill" | "compatible_ash")[]>;
  same_name_count?: number;
  kind: string;
  subjects: string[];
  goals: string[];
  message?: string;
  message_en?: string;
}

export interface PlayerSearchResponse {
  query_conditions?: { applied?: { id: string; label: string; label_en?: string }[]; issues?: string[]; issues_en?: string[];
    clauses?: { kind: string; label?: string }[][];
    notices?: string[]; notices_en?: string[]; equipment_subjects?: string[]; disjunction?: boolean; retention_unavailable?: boolean;
    interpretation?: string; interpretation_en?: string; choices?: { id: string; label: string; label_en?: string }[];
    question?: SearchQuestion };
  ordered_result_ids?: string[] | null;
  schema_version: string;
  build_id: string;
  status: "ok" | "no_results" | "ambiguous";
  total: number;
  groups: SearchGroup<PlayerSearchResult>[];
  weak_results: PlayerSearchResult[];
  next_cursor?: string | null;
  degraded_reason?: string | null;
  facets?: Record<string, { value: string; count: number; label?: string }[]> | null;
  facet_scope?: "strong_matches" | "unavailable" | null;
  requested_scope?: "all" | "base" | "dlc" | null;
  effective_scope?: "all" | "base" | "dlc" | null;
  scope_adjusted?: boolean;
  scope_capability?: ScopeCapability | null;
}

export interface SearchResponse extends PlayerSearchResponse {
  groups: SearchGroup[];
  weak_results: SearchResult[];
  request: Record<string, unknown>;
  query_plan: Record<string, unknown>;
  group_totals: Record<string, number>;
  weak_total: number;
  result_scope?: string;
  retrieval_profile?: string | null;
  backend?: string | null;
  channel_latency_ms?: Record<string, number>;
  scope_adjusted_reason?: string | null;
}

export type DetailAvailability =
  | "available"
  | "partial"
  | "empty"
  | "restricted"
  | "unavailable"
  | "error"
  | "no_data"
  | "not_applicable"
  | "restricted_by_profile"
  | "unsupported_version";

export type DetailContextValue = "shared" | "pve" | "pvp";

export interface DetailContext {
  game_version?: string | null;
  context?: DetailContextValue | null;
  upgrade_level?: number | null;
  affinity?: string | null;
}

export interface DetailSourceReference {
  source_id: string;
  kind?: "fact" | "opinion" | null;
  revision?: string | null;
  captured_at?: string | null;
  game_version?: string | null;
  license?: string | null;
  usage_restrictions?: string | null;
  url?: string | null;
}

export interface EntryIdentity {
  entity_id: string;
  entity_type: string;
  subcategory: string;
  detail_kind: string;
  name_zh?: string | null;
  name_en?: string | null;
  disambiguation_hint?: string | null;
  disambiguation_hint_en?: string | null;
  aliases: string[];
  is_dlc: boolean | null;
  description?: string | null;
  availability: DetailAvailability;
}

export interface DetailFact {
  fact_type?: string | null;
  theme?: string | null;
  subtype?: string | null;
  relation?: string | null;
  basis?: string | null;
  evidence?: string | null;
}

export interface DetailStat {
  game_version?: string | null;
  context?: DetailContextValue | null;
  damage_types?: Record<string, unknown> | null;
  requirements?: Record<string, unknown> | unknown[] | null;
  scaling?: Record<string, unknown> | null;
  weight?: number | null;
  fp_cost?: number | null;
  stamina_cost?: number | null;
  status_buildup?: Record<string, unknown> | null;
  upgrade_level?: number | null;
  affinity?: string | null;
  projection_version?: string | null;
  attack_power?: Record<string, number | null> | null;
  guard_absorption?: Record<string, number | null> | null;
  guard_boost?: number | null;
  defense?: Record<string, number | null> | null;
  damage_negation?: Record<string, number | null> | null;
  resistances?: Record<string, number | null> | null;
  poise?: number | null;
  scaling_coefficients?: Record<string, number | null> | null;
  not_applicable_fields?: string[];
  source_refs?: DetailSourceReference[];
}

export interface EnemyStat {
  variant_id: string;
  disabled_statuses?: string[] | null;
  value_scope: "npc_base";
  encounter?: {
    member_id: string;
    member_type: "boss" | "creature";
    game_version: string;
    basis: "healthbar" | "phase_record";
    instance_count: number | null;
    name_zh: string | null;
    name_en: string | null;
    is_dlc: boolean | null;
  };
  phase: string | null;
  cycle: number | null;
  multiplayer: string | null;
  regions: string[];
  hp: number | null;
  hp_shared?: boolean;
  stance: number | null;
  damage_negation: Record<string, number | null>;
  resistances: Record<string, { state: "known" | "immune" | "unknown"; threshold: number | null }>;
  limitations: string[];
  source_refs: DetailSourceReference[];
}

export interface WeaponDetailData {
  equipment_type: "weapon" | "shield";
  detail_kind: "weapon" | "ammo" | "shield";
  supports_affinity?: boolean;
  available_affinities?: string[];
  available_contexts?: DetailContextValue[];
  available_upgrade_levels?: number[];
  stats: DetailStat[];
}

export interface SkillReferenceValue {
  reference_id: string;
  action_label: string;
  fp_cost_display?: string | null;
  poise_display?: string | null;
  attack_display?: string | null;
  special_modifier_display?: string | null;
  stance_damage_display?: string | null;
  damage_type_display?: string | null;
  notes?: string | null;
  game_version: string;
  source_credit: string;
  verification_status: "manually_transcribed";
}

export interface SkillRecord {
  entity_id: string;
  name_zh?: string | null;
  name_en?: string | null;
  description?: string | null;
  description_en?: string | null;
  classification: "dedicated" | "shared" | "unresolved";
  binding_kind?: "built_in" | "ash_compatible" | "variant" | "unresolved" | null;
  is_primary: boolean;
  slot_role: "default_active" | "compatible_candidate";
  is_default: boolean;
  is_replaceable: boolean;
  compatibility_category?: string | null;
  resolution_status: "resolved" | "unresolved";
  canonical_target: string;
  linked_weapons: Array<{
    entity_id: string;
    name_zh?: string | null;
    name_en?: string | null;
  }>;
  reference_values: SkillReferenceValue[];
  source_refs: DetailSourceReference[];
}

export interface WeaponSkillSlot {
  capacity: 1;
  state: "resolved" | "unresolved";
  active_source: "default";
  default_skill?: SkillRecord | null;
  active_skill?: SkillRecord | null;
  is_replaceable: boolean;
  compatibility_category?: string | null;
  compatible_candidates: SkillRecord[];
}

export interface SkillData {
  records?: SkillRecord[];
  active_slot?: WeaponSkillSlot | null;
}

export interface DropRelationData {
  direction: "creature_to_items" | "item_to_creatures";
  entities: Array<{
    entity_id: string;
    entity_type: string;
    name_zh?: string | null;
    name_en?: string | null;
  }>;
}

export interface EvidenceItem {
  owner_entity_id?: string | null;
  series_id?: string | null;
  upgrade_level?: number | null;
  evidence_id: string;
  evidence_type: string;
  text?: string | null;
  structured_fact?: Record<string, unknown> | null;
  source_refs: DetailSourceReference[];
  game_version?: string | null;
  strength?: string | null;
  title?: string | null;
  language?: "zh" | "en" | "unknown";
  evidence_kind?: string | null;
  related_entities?: Array<{
    entity_id: string;
    entity_type?: string | null;
    name_zh?: string | null;
    name_en?: string | null;
    role: string;
  }>;
  source_summary?: string | null;
  context_excerpt?: string | null;
  merged_evidence_count?: number;
  variant_labels?: string[];
  complete_text?: boolean;
}

export interface DetailSection {
  kind: string;
  availability: DetailAvailability;
  context: DetailContext;
  source_refs: DetailSourceReference[];
  reason?: string | null;
  data?: Record<string, unknown> | null;
}

export type QuestEvidenceLevel = "guide" | "game_script" | "reviewed_derivation" | "unknown";

export interface RewardBranch {
  stage_id: string;
  kind: "optional" | "exclusive" | "failure";
  label_zh: string | null;
  label_en: string | null;
  evidence_level: QuestEvidenceLevel;
}

export interface RewardStep {
  directions?: { zh: string; en: string } | null;
  reward_id: string;
  relation?: "guide_item" | "reward";
  checks?: {
    stage_id: string;
    display_order: number;
    has_warning: boolean;
    alternatives: Omit<RewardBranch, "stage_id">[];
  }[];
  amount: number | null;
  character_id: string;
  character_name: string;
  character_name_en: string | null;
  quest_id: string;
  quest_name: string;
  quest_name_en: string | null;
  stage_id: string;
  display_order: number;
  title_zh: string | null;
  title_en: string | null;
  script_verification_status: QuestStageData["script_verification_status"];
  evidence_level: QuestEvidenceLevel;
  has_warning: boolean;
  branches: RewardBranch[];
}

export interface QuestRewards {
  dataset_id: string;
  build_id: string;
  entity_id: string;
  availability: "available" | "empty" | "no_data" | "not_applicable";
  total: number;
  items: RewardStep[];
  mentions: import("./quest-places").QuestItemMention[];
}

export interface QuestEvidence {
  evidence_id: string;
  field_path: string;
  level: QuestEvidenceLevel;
  note?: string | null;
  source_refs?: DetailSourceReference[];
}

export interface QuestEntityLink {
  entity_id: string;
  role: "character" | "location" | "reward";
  name_zh?: string | null;
  name_en?: string | null;
}

export interface QuestConditionData {
  condition_id: string;
  condition_type: string;
  summary_zh?: string | null;
  summary_en?: string | null;
  operator: string;
  expected_value?: unknown;
  field_evidence: QuestEvidence[];
}

export interface QuestStateChangeData {
  state_change_id: string;
  state_type: string;
  operation: string;
  summary_zh?: string | null;
  summary_en?: string | null;
  resulting_value?: unknown;
  field_evidence: QuestEvidence[];
}

export interface QuestRewardData {
  reward_ref_id: string;
  name_zh?: string | null;
  name_en?: string | null;
  amount?: number | null;
  mapping_status: "mapped" | "unmapped" | "ambiguous";
  entity?: QuestEntityLink | null;
  field_evidence: QuestEvidence[];
}

export interface QuestDialogueLinkData {
  scene_title?: string | null;
  scene_context?: string | null;
  guide_stage_id?: string | null;
  dialogue_link_id: string;
  document_id: string;
  speaker_attribution: "script" | "manual_review" | "unknown";
  speaker?: QuestEntityLink | null;
  listener_label?: string | null;
  lines?: { document_id: string; text: string }[];
  choices?: { label: string; condition?: string | null; response: { document_id: string; text: string }[]; effect: string; evidence_status: "guide" | "game_script" | "unknown" }[];
  field_evidence: QuestEvidence[];
}

export interface QuestTransitionData {
  transition_id: string;
  from_stage_id: string;
  to_stage_id?: string | null;
  transition_type: "normal" | "optional" | "exclusive" | "failure" | "terminal";
  condition_ids: string[];
  branch_group?: string | null;
  label_zh?: string | null;
  label_en?: string | null;
  field_evidence: QuestEvidence[];
}

export interface QuestMention {
  field_path: string;
  start: number;
  end: number;
  label: string;
  entity_id?: string | null;
  mapping_status: "mapped" | "unmapped" | "ambiguous";
  evidence_ids: string[];
}

export interface QuestStageData {
  stage_id: string;
  display_order: number;
  title_zh?: string | null;
  title_en?: string | null;
  recap_zh?: string | null;
  recap_en?: string | null;
  next_zh?: string | null;
  next_en?: string | null;
  hint_zh?: string | null;
  hint_en?: string | null;
  warning_zh?: string | null;
  warning_en?: string | null;
  script_verification_status: "unverified" | "partial" | "verified" | "conflicted";
  conditions: QuestConditionData[];
  state_changes: QuestStateChangeData[];
  locations: QuestEntityLink[];
  dialogue_links: QuestDialogueLinkData[];
  rewards: QuestRewardData[];
  transitions: QuestTransitionData[];
  field_evidence: QuestEvidence[];
  mentions?: QuestMention[];
}

export interface QuestlineData {
  quest_id: string;
  name_zh?: string | null;
  name_en?: string | null;
  scope: "base_game" | "dlc";
  characters: QuestEntityLink[];
  stages: QuestStageData[];
  field_evidence: QuestEvidence[];
}

export interface GuideLink {
  entity_id: string;
  entity_type: string;
  name_zh: string;
  name_en: string;
  direction: "outgoing" | "incoming";
  kind: "default_skill" | "fixed_skill" | "compatible_ash" | "related" | "crafting_ingredient" | "recipe_unlock";
  recipe?: { output_quantity: number; ingredient_quantity: number } | null;
  evidence_id: string;
  evidence_zh: string;
  evidence_en: string;
  qualifier_zh: string | null;
  qualifier_en: string | null;
  source_type: "mod_guide";
}

export interface GuideOutfit {
  members: {
    entity_id: string;
    slot: "chest" | "arms" | "legs";
    name_zh: string;
    name_en: string;
    unit_runes: number;
  }[];
  starting_class_zh: string | null;
  starting_class_en: string | null;
}

export interface GuideSmithing {
  revision: string;
  source_url: string;
  guide_id: string;
  tiers: {
    track: "regular" | "somber";
    entity_id: string;
    first_level: number;
    last_level: number;
    per_level: number;
    unit_runes: number;
    requires_elden_beast: boolean;
  }[];
}

export interface EntryDetailResponse {
  mechanic_links?: {
    entity_id: string;
    entity_type: "mechanic" | "material" | "consumable" | "item";
    name_zh: string;
    name_en: string;
    rule_language: "zh";
  }[];
  starting_gear_links?: {
    entity_id: string;
    entity_type: "class";
    name_zh: string;
    name_en: string;
    kind: "starting_equipment" | "starting_spells";
  }[];
  catalog_navigation?: {
    filters: { facet: string; value: string; label?: string | null }[];
    peers: { id: string; name: string; name_en?: string | null }[];
  };
  guide_smithing?: GuideSmithing | null;
  guide_outfit?: GuideOutfit | null;
  replacements?: {
    dataset: string;
    entity_id: string;
    name: string;
    name_en: string;
    direction: "replaces" | "replaced_by";
    version: string;
  }[];
  mod_stats?: Record<string, number>;
  mod_routes?: { region: string; method: string }[];
  mod_item?: ModItem;
  guide_links?: GuideLink[];
  guide_layout?: Partial<Record<"zh" | "en", { intro_end: number; note_ends: number[]; rows: [start: number, split: number, end: number][] }>>;
  weapon_affinities?: {
    canonical_entity_id: string;
    note?: string | null;
    variants: { entity_id: string; label: string }[];
    source_refs: DetailSourceReference[];
  } | null;
  same_name_configurations?: SameNameConfiguration[];
  place_variants?: Array<{ entity_id: string; kind: "region" | "landmark" | "grace" }>;
  remembrance_rewards?: { entity_id: string; name_zh?: string | null; name_en?: string | null;
    requirements?: unknown; source_refs: DetailSourceReference[]; note?: string | null }[];
  reinforcement?: {
    canonical_entity_id: string;
    selected_level: number;
    variants: { entity_id: string; upgrade_level: number }[];
    source_refs: DetailSourceReference[];
  } | null;
  image?: EntryImage | null;
  schema_version: string;
  build_id: string;
  data_version?: string | null;
  profile: ServiceProfile;
  status: "found";
  entry: EntryIdentity;
  sections: DetailSection[];
  links: {
    self: string;
    relations?: string | null;
    crafting?: string | null;
    legacy_entity?: string | null;
  };
}

export interface RelationGraphEvidence {
  document_id: string;
  quote?: string | null;
  source_url?: string | null;
  source_table?: string | null;
  source_ref?: DetailSourceReference | null;
}

export interface RelationGraphNode {
  entity_id: string;
  game_id?: string | null;
  entity_type: string;
  subcategory: string;
  name_zh?: string | null;
  name_en?: string | null;
  distance: 0 | 1 | 2;
  is_center: boolean;
}

export interface RelationGraphEdge {
  relationship_id: string;
  source_entity_id: string;
  target_entity_id: string;
  relationship_type: string;
  relationship_category: string;
  directionality: "directed" | "symmetric";
  confidence: number;
  certainty: "confirmed" | "high";
  assertion_type: "direct_fact" | "plot_inference";
  inference_note?: string | null;
  event_name?: string | null;
  evidence: RelationGraphEvidence[];
  source_refs: DetailSourceReference[];
  depth: 1 | 2;
  path: string[];
}

export interface RelationGraphResponse {
  schema_version: "relation-graph-v1";
  build_id: string;
  profile: ServiceProfile;
  status: "ok" | "empty";
  center_entity_id: string;
  center: RelationGraphNode;
  nodes: RelationGraphNode[];
  edges: RelationGraphEdge[];
  depth: 1 | 2;
  limit: number;
  total_edges: number;
  next_cursor?: string | null;
  coverage: {
    scope: string;
    reviewed_relation_count: number;
    reachable_relation_count: number;
    returned_relation_count: number;
    requested_depth: 1 | 2;
    is_complete: boolean;
    is_truncated: boolean;
    note: string;
  };
}

export type CraftingDirection = "inputs" | "outputs" | "both";
export type RecipeUnlockStatus = "not_required" | "unmapped" | "mapped";

export interface CraftingLink {
  relation_id: string;
  recipe_id: string;
  direction: CraftingDirection;
  relation_type: "crafts_into";
  source_entity_id: string;
  target_entity_id: string;
  material_entity_id: string;
  product_entity_id: string;
  material_game_id?: string | null;
  product_game_id?: string | null;
  material_name_zh?: string | null;
  material_name_en?: string | null;
  product_name_zh?: string | null;
  product_name_en?: string | null;
  quantity: number;
  output_quantity: number;
  game_version: string;
  unlock_status: RecipeUnlockStatus;
  unlock_entity_id?: string | null;
  source_refs: DetailSourceReference[];
}

export interface CraftingResponse {
  schema_version: "crafting-links-v1";
  build_id: string;
  profile: ServiceProfile;
  entity_id: string;
  direction: CraftingDirection;
  game_version?: string | null;
  status: "ok" | "empty" | "restricted_by_profile" | "unavailable" | "error";
  relationship_state: "available" | "empty" | "restricted" | "unavailable" | "error";
  links: CraftingLink[];
  total_links: number;
  limit: number;
  next_cursor?: string | null;
  is_truncated: boolean;
  note: string;
}

export interface ApiErrorPayload {
  code?: string;
  message?: string;
  detail?: string;
  build_id?: string | null;
}
