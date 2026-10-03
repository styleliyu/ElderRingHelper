import { ApiClientError, type ApiClient } from "../api/client";
import type { CharacterDirectoryResponse, RelationGraphEdge } from "../api/types";
import { createRelationGraph, type RelationGraphController } from "../entry-detail/relation-graph";
import { entryHash } from "../router";

interface Options {
  api: ApiClient;
  query: URLSearchParams;
  navigate: (hash: string) => void;
}

const RELATION_TYPES: Record<string, string> = {
  same_identity: "同一身份", child_of: "子女", sibling_of: "手足", spouse_of: "配偶",
  serves: "侍奉", mentor_of: "指导", hostile_to: "敌对",
  quest_associated_with: "支线关联", key_event_co_participant: "共同事件",
  allied_with: "结盟", family_of: "亲属", associated_with: "相关",
  consort_of: "伴侣", friend_of: "友人", companion_of: "同伴",
};

const CLASSIFICATIONS: Record<string, string> = {
  story_actor: "具名剧情角色",
  anonymous_or_type_actor: "匿名／类型角色",
  world_object: "非人物对象",
  unresolved_placeholder: "身份未明占位",
};

const REVIEW_RESULTS: Record<string, string> = {
  evidenced_subset: "有证据的关系已收录",
  unknown: "关系尚未明确",
  identity_variant: "此形态的关系尚未明确",
  ambiguous_identity: "同名身份待确认",
  not_individual: "匿名或群体的个人关系未明",
  not_character: "非人物对象",
  placeholder: "身份未明，关系未知",
};

function element<K extends keyof HTMLElementTagNameMap>(tag: K, className?: string, text?: string): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function directoryHash(query: URLSearchParams): string {
  return `#/characters${query.size ? `?${query.toString()}` : ""}`;
}

function option(value: string, label: string): HTMLOptionElement {
  const item = element("option", undefined, label);
  item.value = value;
  return item;
}

function relationLabel(edge: RelationGraphEdge): string {
  return RELATION_TYPES[edge.relationship_type] ?? edge.relationship_type.replaceAll("_", " ");
}

export function mountCharactersPage(container: HTMLElement, options: Options): () => void {
  const controller = new AbortController();
  let graph: RelationGraphController | null = null;
  let disposed = false;
  const query = new URLSearchParams(options.query);
  const navigateWith = (updates: Record<string, string | null>): void => {
    const next = new URLSearchParams(query);
    for (const [key, value] of Object.entries(updates)) {
      if (value) next.set(key, value);
      else next.delete(key);
    }
    options.navigate(directoryHash(next));
  };

  const heading = element("div", "section-heading");
  heading.append(
    element("p", "eyebrow", "人物目录"),
    element("h2", undefined, "探索人物与关系"),
    element("p", "muted", "目录保留无边候选；关系只来自已审核的证据。"),
  );
  const form = element("form", "character-filters");
  form.setAttribute("aria-label", "筛选人物目录");
  const name = element("input");
  name.name = "name";
  name.type = "search";
  name.placeholder = "搜索人物名称";
  name.setAttribute("aria-label", "人物名称");
  name.value = query.get("name") ?? "";
  const scope = element("select");
  scope.name = "scope";
  scope.setAttribute("aria-label", "游戏范围");
  scope.append(option("all", "本体与 DLC"), option("base", "本体"), option("dlc", "DLC"));
  scope.value = query.get("scope") ?? "all";
  const type = element("select");
  type.name = "type";
  type.setAttribute("aria-label", "候选类别");
  type.append(option("all", "全部候选"), option("character", "人物"), option("boss", "Boss 候选"), option("creature", "生物候选"));
  type.value = query.get("type") ?? "all";
  const relationType = element("select");
  relationType.name = "relation_type";
  relationType.setAttribute("aria-label", "关系类型");
  relationType.append(option("", "全部关系状态"));
  for (const [key, label] of Object.entries(RELATION_TYPES)) relationType.append(option(key, label));
  relationType.value = query.get("relation_type") ?? "";
  const submit = element("button", "button button--primary", "筛选");
  submit.type = "submit";
  form.append(name, scope, type, relationType, submit);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    navigateWith({
      name: name.value.trim() || null,
      scope: scope.value === "all" ? null : scope.value,
      type: type.value === "all" ? null : type.value,
      relation_type: relationType.value || null,
      cursor: null,
    });
  });

  const status = element("p", "muted", "正在加载人物目录…");
  status.setAttribute("role", "status");
  const result = element("div", "character-results");
  container.append(heading, form, status, result);

  const render = (response: CharacterDirectoryResponse): void => {
    status.textContent = `本次筛选 ${response.total_nodes} 个候选；冻结目录 ${response.coverage.frozen_candidate_count} 项，当前构建可访问 ${response.coverage.available_candidate_count} 项。`;
    result.replaceChildren();
    const coverage = element("div", "coverage-note");
    coverage.append(
      element("strong", undefined, `审核关系 ${response.coverage.reviewed_relation_count} 条`),
      element("p", undefined, `分类已审 ${response.coverage.classification_reviewed_count}/${response.coverage.frozen_candidate_count}；审阅结论已记录 ${response.coverage.relation_reviewed_count}/${response.coverage.frozen_candidate_count}。`),
      element("p", undefined, response.coverage.note),
    );
    result.append(coverage);
    if (!response.nodes.length) {
      result.append(element("p", "muted", "当前筛选没有人物候选。可清除筛选后重试。"));
      return;
    }
    const mode = query.get("view") === "graph" ? "graph" : "list";
    const modes = element("div", "explorer-controls");
    for (const [value, label] of [["list", "目录列表"], ["graph", "关系图"]] as const) {
      const button = element("button", `button button--quiet${mode === value ? " is-active" : ""}`, label);
      button.type = "button";
      button.setAttribute("aria-pressed", String(mode === value));
      button.addEventListener("click", () => navigateWith({ view: value === "graph" ? value : null }));
      modes.append(button);
    }
    result.append(modes);
    const list = element("div", "character-directory-list");
    list.hidden = mode !== "list";
    for (const node of response.nodes) {
      const card = element("article", "character-directory-card");
      const link = element("a", "relation-node-link", node.name_zh ?? node.name_en ?? "未命名人物");
      link.href = entryHash(node.entity_id);
      card.append(link);
      if (node.name_zh && node.name_en) card.append(element("span", "muted", node.name_en));
      const candidateType = { character: "人物", boss: "Boss 候选", creature: "生物候选" }[node.entity_type];
      const labels = [node.is_dlc ? "DLC" : "本体", candidateType];
      const classification = node.classification_review === "reviewed" && node.classification
        ? CLASSIFICATIONS[node.classification] ?? node.classification : "分类待审";
      const relationReview = node.relation_review === "reviewed"
        ? REVIEW_RESULTS[node.relation_review_result ?? ""] ?? "已记录审阅结论"
        : "关系待审阅";
      card.append(element("p", "muted", `${labels.join(" · ")} · 已审关系 ${node.reviewed_edge_count} 条 · ${classification} · ${relationReview}`));
      if (node.relation_review_note) card.append(element("p", "muted", node.relation_review_note));
      const neighborhood = element("a", "text-link", "查看邻域与依据");
      neighborhood.href = `${entryHash(node.entity_id)}?relation_view=list`;
      card.append(neighborhood);
      list.append(card);
    }
    result.append(list);

    const graphPanel = element("div", "relation-graph-view character-directory-graph");
    graphPanel.hidden = mode !== "graph";
    graphPanel.append(element("p", "muted", `本页 ${response.nodes.length} 个候选、${response.edges.length} 条双端均在本页的审核关系；跨页关系请打开人物邻域查看。`));
    const canvas = element("div", "relation-graph-canvas");
    canvas.setAttribute("aria-hidden", "true");
    const graphStatus = element("p", "muted", "正在准备关系图…");
    graphStatus.setAttribute("role", "status");
    const inspector = element("div", "graph-selection", "选择图中人物或关系以查看详情。");
    inspector.tabIndex = -1;
    const keys = element("div", "relation-graph-keys");
    keys.setAttribute("aria-label", "图中人物的键盘入口");
    for (const node of response.nodes) {
      const link = element("a", "graph-key graph-key--node", node.name_zh ?? node.name_en ?? "未命名人物");
      link.href = entryHash(node.entity_id);
      keys.append(link);
    }
    graphPanel.append(graphStatus, canvas, inspector, keys);
    result.append(graphPanel);
    if (mode === "graph") {
      if (navigator.userAgent.toLowerCase().includes("jsdom")) {
        graphStatus.textContent = "此环境不支持图形；下方人物入口仍可使用。";
      } else {
        void createRelationGraph(canvas, response, (selection) => {
          if (selection.kind === "node") {
            const node = response.nodes.find((item) => item.entity_id === selection.id);
            inspector.replaceChildren(element("span", undefined, node?.name_zh ?? node?.name_en ?? "人物"));
            if (node) {
              const link = element("a", "text-link", "打开人物词条");
              link.href = entryHash(node.entity_id);
              inspector.append(link);
            }
          } else {
            const edge = response.edges.find((item) => item.relationship_id === selection.id);
            inspector.replaceChildren();
            if (edge) {
              inspector.append(element("strong", undefined, `${relationLabel(edge)} · ${edge.assertion_type === "direct_fact" ? "直接事实" : "剧情推断"}`));
              for (const evidence of edge.evidence) {
                inspector.append(element("p", undefined, evidence.quote ?? "公开资料不包含文字摘录。"));
                if (evidence.source_url && /^https?:\/\//i.test(evidence.source_url)) {
                  const source = element("a", "text-link", "查看来源");
                  source.href = evidence.source_url;
                  source.target = "_blank";
                  source.rel = "noreferrer noopener";
                  inspector.append(source);
                }
              }
            }
          }
          inspector.focus();
        }).then((created) => {
          if (disposed) created.destroy();
          else { graph = created; graphStatus.textContent = "关系图已就绪；也可使用下方人物入口。"; }
        }).catch(() => { if (!disposed) graphStatus.textContent = "图形暂不可用，下方人物入口仍可使用。"; });
      }
    }
    const pagination = element("div", "pagination relation-pagination");
    pagination.append(element("p", "muted", response.truncated ? "还有后续候选，继续加载下一页。" : "已到末页。"));
    if (response.next_cursor) {
      const next = element("button", "button button--secondary", "下一页");
      next.type = "button";
      next.addEventListener("click", () => navigateWith({ cursor: response.next_cursor ?? null }));
      pagination.append(next);
    }
    result.append(pagination);
  };

  const apiQuery = new URLSearchParams(query);
  apiQuery.delete("view");
  void options.api.characterGraph<CharacterDirectoryResponse>(apiQuery, controller.signal).then(
    (response) => { if (!disposed) render(response); },
    (error: unknown) => {
      if (disposed) return;
      status.textContent = error instanceof ApiClientError && error.status === 409
        ? "目录版本已更新，请清除分页条件重新加载。"
        : "人物目录暂时无法加载，请稍后重试。";
    },
  );
  return () => { disposed = true; controller.abort(); graph?.destroy(); };
}
