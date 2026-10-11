import type {
  CharacterDirectoryResponse,
  DetailSection,
  CraftingResponse,
  DiagnosticsResponse,
  EntryDetailResponse,
  HealthResponse,
  RelationGraphEdge,
  RelationGraphNode,
  RelationGraphResponse,
  SearchEvidence,
  SearchRequest,
  SearchResponse,
  SearchResult,
  ServiceProfile,
} from "./types";

export const fixtureHealth: HealthResponse = {
  schema_version: "p6-ui-fixture-v1",
  build_id: "fixture-public-demo",
  profile: "public-demo",
  status: "ready",
};

export const fixtureDiagnostics: DiagnosticsResponse = {
  schema_version: "p6-ui-fixture-v1",
  build_id: "fixture-public-demo",
  profile: "public-demo",
  status: "ready",
  retrieval: { status: "ready" },
  answering: { status: "disabled" },
  detail: { status: "ready", build_id: "fixture-detail-v1" },
  capabilities: {
    rest: true,
    detail: true,
    ui_enabled: true,
    ui_available: true,
    mcp_enabled: true,
    mcp_http: true,
    mcp_stdio: true,
    random_entry: true,
  },
};

const detailSource = {
  source_id: "fixture-game-data",
  kind: "fact" as const,
  revision: "fixture-v1",
  game_version: "1.16",
  license: "CC BY-NC-SA",
};

function detailSection(kind: string, data: Record<string, unknown> | null, availability: DetailSection["availability"] = "available"): DetailSection {
  return {
    kind,
    availability,
    context: { game_version: "1.16", context: "shared", upgrade_level: null, affinity: null },
    source_refs: availability === "available" ? [detailSource] : [],
    reason: availability === "available" ? null : "fixture availability boundary",
    data,
  };
}

const DETAIL_FIXTURES = {
  "er:weapon:dark-moon-greatsword": {
    type: "weapon", subcategory: "greatsword", kind: "weapon", zh: "暗月大剑", en: "Dark Moon Greatsword",
    description: "侍奉卡利亚女王的月之大剑，是象征誓约的传说武器。",
    sections: [
      detailSection("weapon", { detail_kind: "weapon", equipment_type: "weapon", stats: [{ upgrade_level: 10, affinity: "standard", context: "pve", weight: 10, fp_cost: 32, damage_types: { physical: 200, magic: 240 }, requirements: { strength: 16, dexterity: 11, intelligence: 38 }, scaling: { strength: "D", dexterity: "D", intelligence: "B" }, status_buildup: {} }] }),
    ],
  },
  "demo:armor:carian-knight": { type: "armor", subcategory: "chest", kind: "armor", zh: "卡利亚骑士铠甲", en: "Carian Knight Armor", description: "卡利亚骑士穿戴的铠甲。", sections: [detailSection("armor", { equipment_type: "armor", stats: [{ weight: 10.4, damage_types: { physical: 11.9, magic: 12.9, fire: 11.9, lightning: 9.5, holy: 11.9 } }] })] },
  "er:sorcery:rannis-dark-moon": { type: "sorcery", subcategory: "full_moon", kind: "sorcery", zh: "菈妮的暗月", en: "Ranni's Dark Moon", description: "召唤寒冷暗月的传说魔法。", sections: [detailSection("spell", { spell_type: "sorcery", stats: [{ fp_cost: 57, stamina_cost: 32, requirements: { intelligence: 68 }, status_buildup: { frost: 270 } }] })] },
  "er:character:ranni": { type: "character", subcategory: "npc", kind: "character", zh: "“月之公主”菈妮", en: "Ranni the Witch", description: "以暗月为道路的半神。", sections: [detailSection("relationship_summary", { relation_count: 8, related_entity_ids: [] }), detailSection("generic", { entity_type: "character", subcategory: "npc" })] },
  "demo:character:blaidd": { type: "character", subcategory: "npc", kind: "character", zh: "半狼布莱泽", en: "Blaidd the Half-Wolf", description: "侍奉菈妮的半狼战士。", sections: [detailSection("relationship_summary", { relation_count: 2, related_entity_ids: [] }), detailSection("generic", { entity_type: "character", subcategory: "npc" })] },
  "demo:character:iji": { type: "character", subcategory: "npc", kind: "character", zh: "军师伊吉", en: "War Counselor Iji", description: "侍奉菈妮的巨人铁匠与军师。", sections: [detailSection("relationship_summary", { relation_count: 2, related_entity_ids: [] }), detailSection("generic", { entity_type: "character", subcategory: "npc" })] },
  "demo:creature:black-knife-assassin": { type: "creature", subcategory: "enemy", kind: "creature", zh: "黑刀刺客", en: "Black Knife Assassin", description: "曾参与阴谋之夜的刺客。", sections: [detailSection("relationship_summary", { relation_count: 3, related_entity_ids: [] }), detailSection("generic", { entity_type: "creature", subcategory: "enemy" })] },
  "er:location:moonlight-altar": { type: "location", subcategory: "region", kind: "location", zh: "月光祭坛", en: "Moonlight Altar", description: "湖之利耶尼亚西南方的高地。", sections: [detailSection("location", { description: "从腐败湖深处继续前进，完成相关旅程后可抵达这片高地。" })] },
  "demo:material:smithing-stone": { type: "material", subcategory: "upgrade_material", kind: "material", zh: "锻造石", en: "Smithing Stone", description: "用于强化普通武器的素材。", sections: [detailSection("material", { category: "武器强化素材" }), detailSection("crafting", { records: [] }, "not_applicable")] },
  "demo:material:erdleaf-flower": { type: "material", subcategory: "crafting_material", kind: "material", zh: "落叶花", en: "Erdleaf Flower", description: "在各地都能发现的金色花朵，是常见的制作材料。", sections: [detailSection("material", { category: "制作材料" }), detailSection("crafting", { records: [] })] },
  "demo:consumable:warming-stone": { type: "consumable", subcategory: "consumable", kind: "consumable", zh: "温热石", en: "Warming Stone", description: "消耗专注值，在附近持续恢复血量的制作品。", sections: [detailSection("crafting", { records: [] }), detailSection("generic", { entity_type: "consumable", subcategory: "consumable" })] },
  "demo:consumable:flask": { type: "consumable", subcategory: "consumable", kind: "consumable", zh: "红露滴圣杯瓶", en: "Flask of Crimson Tears", description: "用于恢复血量的圣杯瓶。", sections: [detailSection("generic", { entity_type: "consumable", subcategory: "consumable" })] },
  "demo:item:map": { type: "item", subcategory: "key_item", kind: "item", zh: "地图：宁姆格福", en: "Map: Limgrave", description: "描绘宁姆格福地形的地图。", sections: [detailSection("generic", { entity_type: "item", subcategory: "key_item" })] },
} as const;

const relationNodes: RelationGraphNode[] = [
  { entity_id: "er:character:ranni", entity_type: "character", subcategory: "npc", name_zh: "“月之公主”菈妮", name_en: "Ranni the Witch", distance: 0, is_center: true },
  { entity_id: "demo:character:blaidd", entity_type: "character", subcategory: "npc", name_zh: "半狼布莱泽", name_en: "Blaidd the Half-Wolf", distance: 1, is_center: false },
  { entity_id: "demo:character:iji", entity_type: "character", subcategory: "npc", name_zh: "军师伊吉", name_en: "War Counselor Iji", distance: 1, is_center: false },
  { entity_id: "demo:character:two-fingers", entity_type: "character", subcategory: "faction", name_zh: "双指", name_en: "Two Fingers", distance: 1, is_center: false },
  { entity_id: "demo:character:darriwil", entity_type: "character", subcategory: "enemy", name_zh: "猎犬骑士达瑞威尔", name_en: "Bloodhound Knight Darriwil", distance: 2, is_center: false },
];

const fixtureRelationLabels: Record<string, string> = {
  serves: "侍奉",
  hostile_to: "敌对",
};

function relationEdge(
  id: string,
  source: string,
  target: string,
  type: string,
  depth: 1 | 2,
  assertion: "direct_fact" | "plot_inference" = "direct_fact",
): RelationGraphEdge {
  return {
    relationship_id: id,
    source_entity_id: source,
    target_entity_id: target,
    relationship_type: type,
    relationship_category: type === "hostile_to" ? "hostility" : "allegiance",
    directionality: "directed",
    confidence: assertion === "direct_fact" ? 1 : 0.9,
    certainty: assertion === "direct_fact" ? "confirmed" : "high",
    assertion_type: assertion,
    inference_note: assertion === "plot_inference" ? "由人物行动与相关剧情记录综合判断，并非对白中的直接陈述。" : null,
    event_name: null,
    evidence: [{ document_id: `fixture-evidence-${id}`, quote: `这条关系由审核资料支持：${fixtureRelationLabels[type] ?? "相关"}。`, source_url: null, source_table: null, source_ref: detailSource }],
    source_refs: [detailSource],
    depth,
    path: depth === 1 ? [source, target] : ["er:character:ranni", source, target],
  };
}

const relationEdges: RelationGraphEdge[] = [
  relationEdge("fixture-rel-ranni-blaidd", "er:character:ranni", "demo:character:blaidd", "serves", 1),
  relationEdge("fixture-rel-ranni-iji", "demo:character:iji", "er:character:ranni", "serves", 1),
  relationEdge("fixture-rel-ranni-fingers", "er:character:ranni", "demo:character:two-fingers", "hostile_to", 1, "plot_inference"),
  relationEdge("fixture-rel-blaidd-darriwil", "demo:character:blaidd", "demo:character:darriwil", "hostile_to", 2),
];

export function fixtureRelations(entityId: string, query = new URLSearchParams()): RelationGraphResponse {
  const fixture = DETAIL_FIXTURES[entityId as keyof typeof DETAIL_FIXTURES];
  if (!fixture) throw new Error("fixture entry unavailable");
  const depth = query.get("depth") === "2" ? 2 : 1;
  const center: RelationGraphNode = entityId === "er:character:ranni"
    ? relationNodes[0]!
    : { entity_id: entityId, entity_type: fixture.type, subcategory: fixture.subcategory, name_zh: fixture.zh, name_en: fixture.en, distance: 0, is_center: true };
  const allEdges = entityId === "er:character:ranni" ? relationEdges.filter((edge) => edge.depth <= depth) : [];
  const pageTwo = query.get("cursor") === "fixture-relation-page-2";
  const edges = pageTwo ? allEdges.slice(3) : allEdges.slice(0, 3);
  const nodeIds = new Set([center.entity_id, ...edges.flatMap((edge) => [edge.source_entity_id, edge.target_entity_id]), ...edges.flatMap((edge) => edge.path)]);
  const nodes = entityId === "er:character:ranni" ? relationNodes.filter((node) => nodeIds.has(node.entity_id) && node.distance <= depth) : [center];
  const nextCursor = !pageTwo && allEdges.length > 3 ? "fixture-relation-page-2" : null;
  return {
    schema_version: "relation-graph-v1",
    build_id: "fixture-public-demo",
    profile: "public-demo",
    status: allEdges.length ? "ok" : "empty",
    center_entity_id: entityId,
    center,
    nodes,
    edges,
    depth,
    limit: 3,
    total_edges: allEdges.length,
    next_cursor: nextCursor,
    coverage: {
      scope: "reviewed_p0_relationships",
      reviewed_relation_count: 22,
      reachable_relation_count: allEdges.length,
      returned_relation_count: edges.length,
      requested_depth: depth,
      is_complete: nextCursor === null,
      is_truncated: nextCursor !== null,
      note: allEdges.length ? "这里只展示经过审核、且在当前深度内可到达的关系。" : "当前资料中没有可展示的审核关系。",
    },
  };
}

export function fixtureCharacterDirectory(query = new URLSearchParams()): CharacterDirectoryResponse {
  const nodes = relationNodes.map((node) => ({
    entity_id: node.entity_id,
    entity_type: "character" as const,
    name_zh: node.name_zh,
    name_en: node.name_en,
    is_dlc: node.entity_id === "demo:character:darriwil",
    classification_review: "pending" as const,
    relation_review: "pending" as const,
    reviewed_edge_count: relationEdges.filter((edge) =>
      edge.source_entity_id === node.entity_id || edge.target_entity_id === node.entity_id,
    ).length,
  }));
  const name = (query.get("name") ?? "").toLocaleLowerCase();
  const scope = query.get("scope") ?? "all";
  const entityType = query.get("type") ?? "all";
  const relationType = query.get("relation_type");
  const filtered = nodes.filter((node) =>
    (scope === "all" || (scope === "dlc") === node.is_dlc) &&
    (entityType === "all" || node.entity_type === entityType) &&
    (!name || `${node.name_zh} ${node.name_en}`.toLocaleLowerCase().includes(name)) &&
    (!relationType || relationEdges.some((edge) =>
      edge.relationship_type === relationType &&
      [edge.source_entity_id, edge.target_entity_id].includes(node.entity_id),
    )),
  );
  const offset = Number(/^fixture-character-page-(\d+)$/.exec(query.get("cursor") ?? "")?.[1] ?? "0");
  const page = filtered.slice(offset, offset + 2);
  const pageIds = new Set(page.map((node) => node.entity_id));
  return {
    schema_version: "character-directory-v1",
    build_id: "fixture-public-demo",
    profile: "public-demo",
    nodes: page,
    edges: relationEdges.filter((edge) => pageIds.has(edge.source_entity_id) && pageIds.has(edge.target_entity_id)),
    total_nodes: filtered.length,
    limit: 2,
    next_cursor: offset + 2 < filtered.length ? `fixture-character-page-${offset + 2}` : null,
    truncated: offset + 2 < filtered.length,
    coverage: {
      frozen_candidate_count: 484,
      available_candidate_count: 5,
      classification_reviewed_count: 0,
      relation_reviewed_count: 0,
      reviewed_relation_count: 4,
      status: "incomplete",
      note: "候选分类与逐项关系审核尚未完成。",
    },
  };
}

export function fixtureCrafting(entityId: string, query = new URLSearchParams()): CraftingResponse {
  const fixture = DETAIL_FIXTURES[entityId as keyof typeof DETAIL_FIXTURES];
  if (!fixture) throw new Error("fixture entry unavailable");
  const requested = query.get("direction");
  const direction = requested === "inputs" || requested === "outputs" ? requested : "both";
  const base = {
    relation_id: "fixture-crafting-erdleaf-warming-stone",
    recipe_id: "fixture-recipe-warming-stone",
    relation_type: "crafts_into" as const,
    source_entity_id: "demo:material:erdleaf-flower",
    target_entity_id: "demo:consumable:warming-stone",
    material_entity_id: "demo:material:erdleaf-flower",
    product_entity_id: "demo:consumable:warming-stone",
    material_name_zh: "落叶花",
    material_name_en: "Erdleaf Flower",
    product_name_zh: "温热石",
    product_name_en: "Warming Stone",
    quantity: 1,
    output_quantity: 1,
    game_version: "1.16",
    unlock_status: "unmapped" as const,
    unlock_entity_id: null,
    source_refs: [detailSource],
  };
  const links = [] as CraftingResponse["links"];
  if (entityId === base.product_entity_id && direction !== "outputs") links.push({ ...base, direction: "inputs" });
  if (entityId === base.material_entity_id && direction !== "inputs") links.push({ ...base, direction: "outputs" });
  return {
    schema_version: "crafting-links-v1",
    build_id: "fixture-public-demo",
    profile: "public-demo",
    entity_id: entityId,
    direction,
    game_version: query.get("game_version") || "1.16",
    status: links.length ? "ok" : "empty",
    relationship_state: links.length ? "available" : "empty",
    links,
    total_links: links.length,
    limit: 12,
    next_cursor: null,
    is_truncated: false,
    note: links.length ? "制作数量来自当前版本的审核配方。" : "当前资料中没有符合条件的制作配方。",
  };
}

export function fixtureEntryDetail(entityId: string): EntryDetailResponse {
  const fixture = DETAIL_FIXTURES[entityId as keyof typeof DETAIL_FIXTURES];
  if (!fixture) throw new Error("fixture entry unavailable");
  const overview = detailSection("overview", {
    description: fixture.description,
    facts: [{ relation: "reviewed_summary", evidence: fixture.description }],
  });
  const acquisition = detailSection("acquisition", {
    records: [{ region: "湖之利耶尼亚", location: "月光祭坛", acquisition_type: "reward", earliest_stage: "完成相关旅程", is_repeatable: false }],
  });
  const evidenceSection = detailSection("evidence", {
    items: [{ evidence_id: "fixture-evidence", evidence_type: "reviewed_summary", text: fixture.description, structured_fact: null, source_refs: [detailSource], game_version: "1.16", strength: "strong" }],
  });
  return {
    schema_version: "entry-detail-v1",
    build_id: "fixture-public-demo",
    data_version: "1.16",
    profile: "public-demo",
    status: "found",
    entry: {
      entity_id: entityId,
      entity_type: fixture.type,
      subcategory: fixture.subcategory,
      detail_kind: fixture.kind,
      name_zh: fixture.zh,
      name_en: fixture.en,
      aliases: [],
      is_dlc: false,
      description: fixture.description,
      availability: "available",
    },
    sections: [overview, acquisition, ...fixture.sections, evidenceSection],
    links: {
      self: `/v1/entries/${encodeURIComponent(entityId)}/detail`,
      relations: `/v1/entries/${encodeURIComponent(entityId)}/relations`,
      crafting: `/v1/entries/${encodeURIComponent(entityId)}/crafting`,
      legacy_entity: `/v1/entities/${encodeURIComponent(entityId)}`,
    },
  };
}

function evidence(profile: ServiceProfile, suffix: string, text: string): SearchEvidence {
  const isPublic = profile === "public-demo";
  return {
    evidence_id: `fixture-evidence-${suffix}`,
    evidence_type: "entity_text",
    evidence_kind: "reviewed_summary",
    text,
    structured_fact: null,
    source_refs: [{ source_type: isPublic ? "repository" : "local_dataset", publicly_releasable: isPublic }],
    strength: "strong",
    publicly_releasable: isPublic,
  };
}

function result(
  profile: ServiceProfile,
  entityId: string,
  entityType: string,
  displayName: string,
  reason: string,
  summary: string,
): SearchResult {
  return {
    group_id: entityType,
    entity_id: entityId,
    entity_type: entityType,
    display_name: displayName,
    score: 0.91,
    channels: ["exact", "structured"],
    matched_fields: ["name_zh", "description"],
    reasons: [reason],
    variants: [],
    evidence: [evidence(profile, entityId.replaceAll(":", "-"), summary)],
  };
}

export function fixtureSearchResponse(
  request: SearchRequest,
  profile: ServiceProfile = "public-demo",
): SearchResponse {
  const query = request.query.trim();
  const empty = /无结果|no[ -]?results?/i.test(query);
  const ambiguous = /歧义|ambiguous/i.test(query);
  const weakOnly = /弱结果|weak/i.test(query);
  const degraded = /降级|degraded/i.test(query);
  const pageTwo = request.cursor === "fixture-page-2";
  const buildId = profile === "public-demo" ? "fixture-public-demo" : "fixture-local-full";

  const moonlight = result(
    profile,
    "er:weapon:dark-moon-greatsword",
    "weapon",
    "暗月大剑",
    "名称与主题词同时命中",
    "传说中的大剑，与月之公主的誓约相关；结果正文来自经过投影的检索证据。",
  );
  const ranni = result(
    profile,
    "er:character:ranni",
    "character",
    "“月之公主”菈妮",
    "关系与别名命中",
    "菈妮是与暗月主题相关的人物，关系事实由结构化记录支持。",
  );
  const moonAltar = result(
    profile,
    "er:location:moonlight-altar",
    "location",
    "月光祭坛",
    "地点字段命中",
    "位于湖之利耶尼亚的高地区域，可作为获取路线中的地点证据。",
  );
  const weak = result(
    profile,
    "er:sorcery:rannis-dark-moon",
    "sorcery",
    "菈妮的暗月",
    "部分主题词命中，置信度低于主要结果阈值",
    "魔法名称与暗月主题相关，但没有满足当前查询的全部约束。",
  );

  let groups: SearchResponse["groups"] = [];
  let weakResults: SearchResult[] = [];
  let status: SearchResponse["status"] = "ok";
  let nextCursor: string | null = null;

  if (empty) {
    status = "no_results";
  } else if (weakOnly) {
    status = "no_results";
    weakResults = [weak];
  } else if (pageTwo) {
    groups = [{ name: "地点", total: 1, results: [moonAltar] }];
  } else {
    status = ambiguous ? "ambiguous" : "ok";
    groups = [
      { name: "装备", total: 1, results: [moonlight] },
      { name: "人物", total: 1, results: [ranni] },
    ];
    weakResults = [weak];
    nextCursor = "fixture-page-2";
  }

  return {
    schema_version: "p1-search-v1",
    build_id: buildId,
    status,
    request: { ...request },
    query_plan: { intent: ambiguous ? "ambiguous" : "fixture" },
    total: groups.reduce((total, group) => total + group.results.length, 0),
    group_totals: Object.fromEntries(groups.map((group) => [group.name, group.total])),
    groups,
    weak_total: weakResults.length,
    weak_results: weakResults,
    next_cursor: nextCursor,
    retrieval_profile: "hybrid",
    backend: "fixture",
    channel_latency_ms: { exact: 1.2, structured: 2.8 },
    degraded_reason: degraded ? "向量通道暂不可用，当前结果来自精确与结构化检索。" : null,
  };
}

function fixtureRequest(init?: RequestInit): SearchRequest {
  if (typeof init?.body !== "string") throw new Error("fixture search requires a JSON body");
  return JSON.parse(init.body) as SearchRequest;
}

export function fixtureResponse(path: string, init?: RequestInit): unknown {
  if (path === "/v1/health") return fixtureHealth;
  if (path === "/v1/diagnostics") return fixtureDiagnostics;
  if (path === "/v1/catalog") return { build_id: "fixture-public-demo", total: 0, offset: 0, limit: 30, items: [], facets: {} };
  if (path === "/v1/search") return fixtureSearchResponse(fixtureRequest(init));
  if (path.startsWith("/v1/entities/random")) {
    const excluded = new URLSearchParams(path.split("?", 2)[1] ?? "").get("exclude_entity_id");
    const ids = Object.keys(DETAIL_FIXTURES).filter((id) => id !== excluded);
    return { status: ids.length ? "found" : "empty", entity_id: ids[0] ?? null, build_id: "fixture-detail-v1" };
  }
  if (path.startsWith("/v1/characters/graph")) return fixtureCharacterDirectory(new URLSearchParams(path.split("?", 2)[1] ?? ""));
  const detailMatch = /^\/v1\/entries\/([^/]+)\/detail(?:\?.*)?$/.exec(path);
  if (detailMatch?.[1]) return fixtureEntryDetail(decodeURIComponent(detailMatch[1]));
  const relationMatch = /^\/v1\/entries\/([^/]+)\/relations(?:\?(.*))?$/.exec(path);
  if (relationMatch?.[1]) return fixtureRelations(decodeURIComponent(relationMatch[1]), new URLSearchParams(relationMatch[2] ?? ""));
  const craftingMatch = /^\/v1\/entries\/([^/]+)\/crafting(?:\?(.*))?$/.exec(path);
  if (craftingMatch?.[1]) return fixtureCrafting(decodeURIComponent(craftingMatch[1]), new URLSearchParams(craftingMatch[2] ?? ""));
  throw new Error(`fixture unavailable for ${path}`);
}
