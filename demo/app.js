const $ = (selector) => document.querySelector(selector);

const queryInput = $("#query-input");
const results = $("#results");
const answer = $("#answer");
const notice = $("#notice");
const resultMeta = $("#result-meta");
const answerStatus = $("#answer-status");
const entityPanel = $("#entity-panel");
const entityDetail = $("#entity-detail");
const entityStatus = $("#entity-status");

function clear(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

function text(value, fallback = "") {
  return value === null || value === undefined || value === "" ? fallback : String(value);
}

function addText(parent, tag, value, className = "") {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.textContent = text(value);
  parent.appendChild(node);
  return node;
}

function showNotice(message, kind = "info") {
  notice.hidden = !message;
  notice.className = `notice ${kind}`;
  notice.textContent = message || "";
}

function sourceLabel(source) {
  if (!source || typeof source !== "object") return "source unavailable";
  const ids = Array.isArray(source.record_ids) && source.record_ids.length
    ? ` · ${source.record_ids.join(", ")}`
    : "";
  return `${text(source.source_id, "source")} · ${text(source.revision, "unversioned")}${ids}`;
}

function displayName(entity) {
  return text(entity && (entity.name_zh || entity.name_en), "未命名实体");
}

const FIELD_LABELS = {
  affinity: "质变",
  acquisition_type: "获取方式",
  basis: "依据类型",
  certainty: "确定性",
  confidence: "置信度",
  context: "数据场景",
  damage_types: "攻击力",
  earliest_stage: "最早阶段",
  evidence: "依据",
  fact_type: "事实类型",
  fp_cost: "专注消耗",
  game_id: "游戏 ID",
  game_version: "游戏版本",
  identity_id: "身份 ID",
  is_repeatable: "可重复",
  location: "地点",
  form_id: "形态 ID",
  prerequisites: "前置条件",
  region: "区域",
  relation: "关系",
  relationship_type: "关系类型",
  requirements: "能力需求",
  scaling: "能力加成",
  stamina_cost: "精力消耗",
  status_buildup: "异常累积",
  subtype: "子类型",
  theme: "主题",
  upgrade_level: "强化等级",
  verification_status: "验证状态",
  weight: "重量",
};

function fieldLabel(key) {
  return FIELD_LABELS[key] || String(key).replaceAll("_", " ");
}

function valueText(value) {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "boolean") return value ? "是" : "否";
  if (Array.isArray(value)) return value.length ? value.map(valueText).join("、") : "—";
  if (typeof value === "object") {
    const parts = Object.entries(value).map(([key, item]) => `${fieldLabel(key)} ${valueText(item)}`);
    return parts.length ? parts.join(" · ") : "—";
  }
  return String(value);
}

function addDefinitionGrid(parent, values, keys) {
  const entries = keys
    .filter((key) => values[key] !== null && values[key] !== undefined && values[key] !== "")
    .map((key) => [fieldLabel(key), valueText(values[key])]);
  if (!entries.length) return;
  const grid = document.createElement("dl");
  grid.className = "definition-grid";
  entries.forEach(([label, value]) => {
    addText(grid, "dt", label);
    addText(grid, "dd", value);
  });
  parent.appendChild(grid);
}

function renderEvidence(parent, evidence) {
  const box = document.createElement("div");
  box.className = "evidence";
  addText(box, "div", `${text(evidence.evidence_id)} · ${text(evidence.evidence_type, "evidence")}`, "evidence-id");
  if (evidence.text) addText(box, "p", evidence.text, "evidence-text");
  if (evidence.structured_fact) addText(box, "pre", JSON.stringify(evidence.structured_fact, null, 2), "fact");
  const source = evidence.source_refs && evidence.source_refs[0];
  if (source) addText(box, "small", sourceLabel(source), "source");
  parent.appendChild(box);
}

function renderSearch(payload) {
  clear(results);
  resultMeta.textContent = `${text(payload.status)} · ${text(payload.total, 0)} 条结果 · build ${text(payload.build_id)}`;
  if (!payload.groups || payload.groups.length === 0) {
    results.className = "results empty";
    results.textContent = payload.status === "no_results"
      ? "当前索引没有找到相关实体或证据。"
      : "没有可展示的结果。";
    return;
  }
  results.className = "results";
  payload.groups.forEach((group) => {
    const groupBox = document.createElement("div");
    groupBox.className = "result-group";
    addText(groupBox, "h3", `${text(group.name)} · ${text(group.total, 0)}`);
    (group.results || []).forEach((item) => {
      const card = document.createElement("article");
      card.className = "result-card";
      const title = document.createElement("div");
      title.className = "result-title";
      const entityLink = document.createElement("button");
      entityLink.className = "entity-link";
      entityLink.type = "button";
      entityLink.textContent = item.display_name;
      entityLink.addEventListener("click", () => openEntity(item.entity_id));
      title.appendChild(entityLink);
      addText(title, "span", `${text(item.entity_type)} · ${text(item.entity_id)}`, "muted");
      card.appendChild(title);
      addText(card, "p", (item.reasons || []).join("；"), "reason");
      addText(card, "small", `channels: ${(item.channels || []).join(", ") || "n/a"}`, "channels");
      (item.evidence || []).forEach((evidence) => renderEvidence(card, evidence));
      groupBox.appendChild(card);
    });
    results.appendChild(groupBox);
  });
}

function renderDetailCollection(parent, title, rows, keys) {
  if (!Array.isArray(rows) || !rows.length) return;
  const section = document.createElement("section");
  section.className = "detail-section";
  addText(section, "h2", `${title} · ${rows.length}`);
  const grid = document.createElement("div");
  grid.className = "detail-card-grid";
  rows.forEach((row) => {
    const card = document.createElement("article");
    card.className = "detail-card";
    addDefinitionGrid(card, row, keys);
    grid.appendChild(card);
  });
  section.appendChild(grid);
  parent.appendChild(section);
}

function renderRelations(parent, payload) {
  if (!payload.relations || !payload.relations.length) return;
  const related = new Map((payload.related_entities || []).map((item) => [item.entity_id, item]));
  const section = document.createElement("section");
  section.className = "detail-section";
  addText(section, "h2", `人物与实体关系 · ${payload.relations.length}`);
  payload.relations.forEach((relation) => {
    const row = document.createElement("article");
    row.className = "relation-card";
    const otherId = relation.source_entity_id === payload.entity.entity_id
      ? relation.target_entity_id
      : relation.source_entity_id;
    const other = related.get(otherId);
    addText(row, "strong", `${fieldLabel(relation.relationship_type)} · ${displayName(other || { name_zh: otherId })}`);
    addText(row, "p", `${text(relation.certainty, "unknown")} · ${text(relation.assertion_type, "unknown")}`, "muted");
    if (relation.inference_note) addText(row, "p", relation.inference_note, "reason");
    if (otherId) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "text-button";
      button.textContent = "查看关联实体 →";
      button.addEventListener("click", () => openEntity(otherId));
      row.appendChild(button);
    }
    section.appendChild(row);
  });
  parent.appendChild(section);
}

function renderEntity(payload) {
  clear(entityDetail);
  if (payload.status !== "found" || !payload.entity) {
    entityStatus.textContent = "未找到";
    entityStatus.className = "status-pill status-provider_error";
    addText(entityDetail, "p", "该实体不存在，或不属于当前数据范围。", "error-text");
    return;
  }
  const entity = payload.entity;
  entityStatus.textContent = "已载入";
  entityStatus.className = "status-pill status-ok";

  const hero = document.createElement("header");
  hero.className = "entity-hero";
  addText(hero, "p", `${text(entity.entity_type)} · ${text(entity.subcategory)} · ${entity.is_dlc ? "DLC" : "本体"}`, "eyebrow");
  addText(hero, "h1", displayName(entity));
  if (entity.name_en && entity.name_en !== entity.name_zh) addText(hero, "p", entity.name_en, "entity-english");
  if (entity.description) addText(hero, "p", entity.description, "entity-description");
  addDefinitionGrid(hero, entity, ["game_id", "identity_id", "form_id", "verification_status"]);
  entityDetail.appendChild(hero);

  const aliases = (payload.aliases || [])
    .map((item) => item.alias)
    .filter((value, index, values) => value && values.indexOf(value) === index);
  if (aliases.length) {
    const section = document.createElement("section");
    section.className = "detail-section";
    addText(section, "h2", "名称与别名");
    const tags = document.createElement("div");
    tags.className = "tag-list";
    aliases.forEach((alias) => addText(tags, "span", alias, "tag"));
    section.appendChild(tags);
    entityDetail.appendChild(section);
  }

  renderDetailCollection(entityDetail, "主题与事实", payload.facts, [
    "fact_type", "theme", "subtype", "relation", "basis", "evidence",
  ]);
  renderDetailCollection(entityDetail, "属性数据", payload.stats, [
    "context", "upgrade_level", "affinity", "damage_types", "requirements", "scaling",
    "weight", "fp_cost", "stamina_cost", "status_buildup", "game_version",
  ]);
  renderDetailCollection(entityDetail, "获取方式", payload.acquisitions, [
    "region", "location", "acquisition_type", "requirements", "prerequisites",
    "earliest_stage", "is_repeatable", "verification_status",
  ]);
  renderRelations(entityDetail, payload);

  if (payload.evidence && payload.evidence.length) {
    const section = document.createElement("section");
    section.className = "detail-section";
    const visible = payload.evidence.slice(0, 24);
    addText(section, "h2", `文本证据 · ${payload.evidence.length}`);
    visible.forEach((item) => renderEvidence(section, item));
    if (visible.length < payload.evidence.length) {
      addText(section, "p", `为保持页面流畅，仅显示前 ${visible.length} 条。`, "muted");
    }
    entityDetail.appendChild(section);
  }
}

async function request(path, options = {}) {
  const response = await fetch(path, { headers: { "content-type": "application/json" }, ...options });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(`${response.status} ${payload.message || payload.detail || "request failed"}`);
  return payload;
}

async function openEntity(entityId, updateHistory = true) {
  if (!entityId) return;
  if (updateHistory) history.pushState({ entityId }, "", `#entity/${encodeURIComponent(entityId)}`);
  entityPanel.hidden = false;
  document.body.classList.add("detail-open");
  entityStatus.textContent = "加载中";
  entityStatus.className = "status-pill";
  clear(entityDetail);
  addText(entityDetail, "p", "正在读取实体详情…", "muted");
  window.scrollTo({ top: 0, behavior: "smooth" });
  try {
    renderEntity(await request(`/v1/entities/${encodeURIComponent(entityId)}`));
  } catch (error) {
    entityStatus.textContent = "加载失败";
    entityStatus.className = "status-pill status-provider_error";
    clear(entityDetail);
    addText(entityDetail, "p", error.message, "error-text");
  }
}

function closeEntity(updateHistory = true) {
  entityPanel.hidden = true;
  document.body.classList.remove("detail-open");
  if (updateHistory && location.hash.startsWith("#entity/")) {
    if (history.state && history.state.entityId) history.back();
    else history.replaceState(null, "", `${location.pathname}${location.search}`);
  }
}

function syncEntityRoute() {
  if (!location.hash.startsWith("#entity/")) {
    closeEntity(false);
    return;
  }
  try {
    openEntity(decodeURIComponent(location.hash.slice("#entity/".length)), false);
  } catch (_error) {
    closeEntity(false);
  }
}

function renderAnswer(payload) {
  clear(answer);
  answerStatus.textContent = text(payload.status, "unknown");
  answerStatus.className = `status-pill status-${text(payload.status, "unknown")}`;
  if (payload.answer) addText(answer, "p", payload.answer, "answer-text");
  if (payload.error) {
    addText(answer, "p", `${text(payload.error.category)}：${text(payload.error.message)}`, "error-text");
  }
  if (payload.fallback) {
    addText(answer, "p", `已使用 ${text(payload.fallback.kind, "structured fallback")}；生成未被隐藏。`, "fallback-text");
  }
  if (payload.claims && payload.claims.length) {
    const claims = document.createElement("div");
    claims.className = "claims";
    addText(claims, "h3", "声明与引用");
    payload.claims.forEach((claim) => {
      const row = document.createElement("div");
      row.className = "claim";
      addText(row, "p", claim.text);
      addText(row, "small", `${text(claim.confidence, "uncertain")} · ${(claim.evidence_ids || []).join(", ")}`, "source");
      claims.appendChild(row);
    });
    answer.appendChild(claims);
  }
  if (payload.evidence && payload.evidence.length) {
    const evidenceBox = document.createElement("div");
    evidenceBox.className = "answer-evidence";
    addText(evidenceBox, "h3", "答案证据");
    payload.evidence.forEach((item) => renderEvidence(evidenceBox, item));
    answer.appendChild(evidenceBox);
  }
  if (payload.generation_diagnostics && Object.keys(payload.generation_diagnostics).length) {
    const invoked = payload.generation_diagnostics.provider_invoked ? "已调用生成器" : "未调用生成器";
    const evidenceCount = text(payload.generation_diagnostics.evidence_count, 0);
    addText(answer, "small", `运行摘要：${invoked} · ${evidenceCount} 条证据。完整信息可在“查看诊断”中检查。`, "diagnostic-line");
  }
  if (!answer.firstChild) {
    answer.className = "answer empty";
    answer.textContent = "该请求没有可生成的答案。";
  } else {
    answer.className = "answer";
  }
}

async function runSearch(query) {
  showNotice("检索中…");
  const payload = await request("/v1/search", { method: "POST", body: JSON.stringify({ query, limit_per_group: 10 }) });
  renderSearch(payload);
  showNotice("检索完成；点击结果名称可查看详情。", "success");
  return payload;
}

async function runAnswer(query) {
  answerStatus.textContent = "运行中";
  showNotice("正在检索并组织引用式答案…");
  const [searchPayload, answerPayload] = await Promise.all([
    request("/v1/search", { method: "POST", body: JSON.stringify({ query, limit_per_group: 10 }) }),
    request("/v1/answer", { method: "POST", body: JSON.stringify({ query }) }),
  ]);
  renderSearch(searchPayload);
  renderAnswer(answerPayload);
  showNotice("问答完成；请同时查看状态、声明和证据。", "success");
}

async function run(query, mode = "search") {
  const cleanQuery = query.trim();
  if (!cleanQuery) return;
  queryInput.value = cleanQuery;
  try {
    if (mode === "answer") await runAnswer(cleanQuery);
    else await runSearch(cleanQuery);
  } catch (error) {
    showNotice(error.message, "error");
    clear(results);
    addText(results, "p", "API 请求失败，请查看运行诊断。", "error-text");
  }
}

$("#query-form").addEventListener("submit", (event) => {
  event.preventDefault();
  run(queryInput.value, "search");
});
$("#answer-button").addEventListener("click", () => run(queryInput.value, "answer"));
document.querySelectorAll(".journey").forEach((button) => {
  button.addEventListener("click", () => run(button.dataset.query, button.dataset.mode));
});

async function loadHealth() {
  try {
    const [health, version] = await Promise.all([request("/v1/health"), request("/v1/version")]);
    const badge = $("#health-badge");
    badge.textContent = `${health.status} · ${health.profile} · ${version.build_id}`;
    badge.className = "badge badge-good";
    const local = health.profile === "local-full";
    $("#profile-badge").textContent = local ? "local-full · 完整本机索引" : "public-demo · 5 条合成实体";
    $("#page-title").textContent = local ? "本地知识库测试台" : "公开演示切片";
    $("#page-lede").textContent = local
      ? "检索本机已构建的完整索引，并从结果进入人物、物品、地点等实体详情页。"
      : "当前是仅含 5 条合成实体的发布安全演示；如需完整检索，请用默认 local-full 模式启动。";
    $("#data-hint").textContent = local
      ? "当前读取本机只读完整索引；离线 FakeProvider 不发送网络请求。点击结果名称可进入详情页。"
      : "当前只读取仓库内合成公开目录，不会回退本机完整数据。点击结果名称可进入详情页。";
    $("#footer-data").textContent = local ? "数据：local-full read-only index" : "数据：synthetic public-safe catalog";
    const journeyQueries = local
      ? ["名刀月隐", "火焰", "腐败湖", "菈妮 拉塔恩", "名刀月隐需要什么属性"]
      : ["月冠学者", "火焰", "雾谷观测台", "焰星短刃 雾谷观测台", "焰星短刃在哪里获得"];
    document.querySelectorAll(".journey").forEach((button, index) => {
      button.dataset.query = journeyQueries[index];
      const label = button.querySelector("small");
      if (label) label.textContent = journeyQueries[index];
    });
  } catch (error) {
    $("#health-badge").textContent = "API 未就绪";
    $("#health-badge").className = "badge badge-bad";
    showNotice(error.message, "error");
  }
}

async function loadDiagnostics() {
  try {
    const payload = await request("/v1/diagnostics");
    $("#diagnostics").textContent = JSON.stringify(payload, null, 2);
  } catch (error) {
    $("#diagnostics").textContent = error.message;
  }
}

$("#diagnostics-button").addEventListener("click", async () => {
  $("#diagnostics-panel").hidden = false;
  await loadDiagnostics();
});
$("#close-diagnostics").addEventListener("click", () => { $("#diagnostics-panel").hidden = true; });
$("#close-entity").addEventListener("click", () => closeEntity(true));
window.addEventListener("hashchange", syncEntityRoute);
loadHealth();
syncEntityRoute();
