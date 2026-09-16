export type ServiceProfile = "local-full" | "public-demo";

export interface ApiEnvelope {
  schema_version: string;
  build_id: string | null;
  profile?: ServiceProfile | null;
  status: string;
}

export interface HealthResponse extends ApiEnvelope {
  status: "ready" | "not_ready";
}

export interface IntegrationCapabilities {
  rest: boolean;
  detail: boolean;
  ui_enabled: boolean;
  ui_available: boolean;
  mcp_enabled: boolean;
  mcp_http: boolean;
  mcp_stdio: boolean;
}

export interface DiagnosticsResponse extends ApiEnvelope {
  status: "ready" | "not_ready";
  profile?: ServiceProfile | null;
  retrieval: Record<string, unknown>;
  answering: Record<string, unknown>;
  capabilities: IntegrationCapabilities;
}

export interface SearchRequest {
  query: string;
  entity_types?: string[];
  content_scope?: "all" | "base" | "dlc";
  stat_context?: "any" | "default_pve" | "shared" | "pve" | "pvp";
  limit?: number;
  limit_per_group?: number;
  require_all_terms?: boolean;
  filters?: Record<string, string | number | null | undefined>;
  cursor?: string | null;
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

export interface SearchResult {
  group_id: string;
  entity_id: string;
  entity_type: string;
  display_name: string;
  score: number;
  channels: string[];
  matched_fields: string[];
  reasons: string[];
  variants: Record<string, unknown>[];
  evidence: SearchEvidence[];
}

export interface SearchGroup {
  name: string;
  total: number;
  results: SearchResult[];
}

export interface SearchResponse {
  schema_version: string;
  build_id: string;
  status: "ok" | "no_results" | "ambiguous";
  request: Record<string, unknown>;
  query_plan: Record<string, unknown>;
  total: number;
  group_totals: Record<string, number>;
  groups: SearchGroup[];
  weak_total: number;
  weak_results: SearchResult[];
  next_cursor?: string | null;
  retrieval_profile?: string | null;
  backend?: string | null;
  channel_latency_ms?: Record<string, number>;
  degraded_reason?: string | null;
}

export type DetailAvailability =
  | "available"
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
  aliases: string[];
  is_dlc: boolean;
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
}

export interface EvidenceItem {
  evidence_id: string;
  evidence_type: string;
  text?: string | null;
  structured_fact?: Record<string, unknown> | null;
  source_refs: DetailSourceReference[];
  game_version?: string | null;
  strength?: string | null;
}

export interface DetailSection {
  kind: string;
  availability: DetailAvailability;
  context: DetailContext;
  source_refs: DetailSourceReference[];
  reason?: string | null;
  data?: Record<string, unknown> | null;
}

export interface EntryDetailResponse {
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
    legacy_entity: string;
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
  status: "ok" | "empty" | "restricted_by_profile";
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
