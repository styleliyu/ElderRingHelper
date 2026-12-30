import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient, ApiClientError } from "../api/client";
import type { RouteClue } from "../api/map-routes";
import type { DetailSection, EntryDetailResponse } from "../api/types";
import { setLocale } from "../i18n";
import { mountRouteDetail } from "./route-detail";

const member = "er:weapon:22";
const clue: RouteClue = {
  route_id: "0".repeat(64), source_kind: "acquisition", evidence_scope: "member",
  member_id: member, entity_id: "er:weapon:20", acquisition_id: "route:11",
  entity_type: "weapon", name: "主条目", name_en: "Article", scope: "base", method: "pickup",
  source_entity_id: null, has_conditions: true, place_id: null, precision: "text",
  region: "North", region_zh: "北境", region_status: "derived", region_id: null,
  location: "Tower", location_zh: "塔楼",
};
const first = {
  acquisition_id: clue.acquisition_id, acquisition_type: "pickup",
  region: "North", region_zh: "北境", location: "Tower", location_zh: "塔楼",
  prerequisites: [{ summary_zh: "先找到信物", summary_en: "Find the token", entity_id: "er:goods:12" },
    { summary_zh: "从后门进入", summary_en: "Use the rear gate" }],
  source_refs: [{ source_id: "local_regulation" }, { url: "https://first.example/route" }],
};
const other = {
  ...first, acquisition_id: "route:12", prerequisites: [{ summary_zh: "另一条路的条件" }],
  source_refs: [{ url: "https://other.example/" }],
};
function section(records: unknown[] = [first, other]): DetailSection {
  return {
    kind: "acquisition", availability: "available", context: { context: "shared" },
    source_refs: [{ source_id: "misc", url: "https://whole-section.example/" }], data: { records },
  };
}
function detail(sections = [section()]): EntryDetailResponse {
  return {
    status: "found", profile: "local-full", build_id: "v1", schema_version: "fixture",
    entry: {
      availability: "available", entity_id: member, entity_type: "weapon", subcategory: "blade",
      detail_kind: "weapon", name_zh: "试验武器", name_en: "Test weapon", aliases: [], is_dlc: false,
      disambiguation_hint: "灰色刀柄", disambiguation_hint_en: "Grey hilt",
    },
    links: { self: "", legacy_entity: "" }, sections,
  };
}
function setup() {
  const api = new ApiClient({ mode: "fixture" });
  const request = vi.spyOn(api, "entryDetail").mockResolvedValue(detail());
  const controller = new AbortController();
  const mount = (changes: Partial<RouteClue> = {}, build = "v1", signal = controller.signal) => {
    const host = document.createElement("div");
    document.body.append(host);
    mountRouteDetail(host, { ...clue, ...changes }, build, api, signal);
    return host.querySelector<HTMLDetailsElement>(".map-route-detail")!;
  };
  return { api, request, controller, mount };
}
async function toggle(panel: HTMLDetailsElement) {
  const changed = new Promise<void>(resolve => panel.addEventListener("toggle", () => resolve(), { once: true }));
  panel.open = !panel.open;
  await changed;
  await Promise.resolve();
}
afterEach(() => {
  vi.restoreAllMocks();
  setLocale("zh", false);
  document.body.replaceChildren();
});

describe("map route detail", () => {
  it.each(["convergence", "the-hollow-throne"])("keeps the %s guide sentence once alongside its citation", async dataset => {
    const api = new ApiClient({ datasetId: dataset });
    const controller = new AbortController();
    const author = dataset === "the-hollow-throne";
    const method = author ? "author_guide" : "unknown";
    const guide_source = author ? "author_guide" : "in_game_guide";
    const credit = "表8（正文第35页）";
    const action = "打倒守门人后获得";
    const summary_zh = author ? "作者说明 · " + credit + "  " + action : action;
    const requirements = author ? { requirements: [{ summary_zh }] }
      : { prerequisites: [{ summary_zh, mapping_status: guide_source }] };
    vi.spyOn(api, "entryDetail").mockResolvedValue(detail([section([{
      acquisition_type: method, acquisition_id: clue.acquisition_id, ...requirements,
    }])]));
    for (const matches of [true, false]) {
      const shell = document.createElement("li");
      shell.className = "map-clue";
      shell.innerHTML = '<strong></strong><div class="map-guide-hint"></div><div></div>';
      shell.firstElementChild!.textContent = author ? "作者说明" : "游戏内指引";
      const displayed = matches ? summary_zh : "打倒守门人后返回赐福";
      const hint = shell.querySelector(".map-guide-hint")!;
      hint.textContent = displayed.replace(/^作者说明 · /, "");
      document.body.append(shell);
      mountRouteDetail(shell.lastElementChild as HTMLElement, { ...clue, method, guide_source, guide_hint_zh: displayed }, "v1", api, controller.signal);
      const panel = shell.querySelector("details")!;
      await toggle(panel);
      expect(hint.textContent).toBe(displayed.replace(/^作者说明 · /, ""));
      expect(shell.textContent?.split(action)).toHaveLength(2);
      expect(panel.textContent).toContain(author ? credit : "法魂职业指南");
      expect(panel.querySelector(".acquisition-details")).toBeNull();
      expect(panel.querySelector(".acquisition-card > p.muted")?.textContent).toContain(author ? credit : "法魂职业指南");
      expect(panel.querySelector(".map-route-detail__item a")?.getAttribute("href")).toBe("#/entry/er%3Aweapon%3A22");
    }
    controller.abort();
  });

  it("retains the exact map translation alongside the original merchant clue and price", async () => {
    const { mount, request } = setup();
    const acquisition_id = "er-ap:13:24:" + member;
    request.mockResolvedValue(detail([section([{
      acquisition_id, acquisition_type: "merchant", region: "North", region_zh: "北境",
      location: "North :: Sword - from Nomadic Merchant (1)",
      requirements: [{ currency: "runes", quantity: 200 }],
    }])]));
    const location_zh = "从流浪商人处获得（第 1 处）（具体商人待确认）";
    const panel = mount({ acquisition_id, method: "merchant", location: "from Nomadic Merchant (1)", location_zh });
    await toggle(panel);
    expect(panel.querySelector(".acquisition-card > p")?.textContent).toBe("北境 · " + location_zh);
    expect(panel.querySelector(".acquisition-original p")?.textContent).toBe("North · from Nomadic Merchant (1)");
    expect(panel.querySelector(".acquisition-price")?.textContent).toContain("200 卢恩");
  });

  it("reads only on expansion, requests the exact member, and ignores other locations, images and references", async () => {
    const { mount, request, controller } = setup();
    request.mockResolvedValue(detail([section(), {
      ...section(), kind: "geography", data: {
        map_images: [{ data_uri: "data:image/png;base64,AA==", caption: "无关图片" }],
        positions: [{ role: "pickup", label: "同地区另一坐标" }],
      },
    }]));
    const panel = mount();
    expect(panel.querySelector("summary")?.textContent).toBe("条件与路线");
    expect(panel.querySelector("summary")?.getAttribute("aria-label")).toContain("查看取得条件与路线");
    expect(request).not.toHaveBeenCalled();
    await toggle(panel);
    expect(request).toHaveBeenCalledWith(member, new URLSearchParams(), controller.signal);
    expect(panel.querySelector(".map-route-detail__item a")?.getAttribute("href")).toBe("#/entry/er%3Aweapon%3A22");
    expect(panel.textContent).toContain("试验武器");
    expect(panel.textContent).toContain("灰色刀柄");
    expect(panel.textContent).toContain("北境 · 塔楼");
    expect(panel.querySelectorAll(".acquisition-conditions li")).toHaveLength(2);
    expect(panel.querySelector(".acquisition-conditions a")?.getAttribute("href")).toContain("er%3Agoods%3A12");
    expect(panel.querySelector(".acquisition-details[open] > .acquisition-references")?.textContent).toContain("first.example");
    expect(panel.querySelector(".acquisition-references summary")).toBeNull();
    expect(panel.textContent).not.toMatch(/另一条路|other\.example|whole-section|无关图片|另一坐标/);
    expect(panel.querySelector("img")).toBeNull();
    await toggle(panel);
    await toggle(panel);
    expect(request).toHaveBeenCalledTimes(1);
  });

  it("shares a pending member request across distinct clues only within one page", async () => {
    const { mount, request } = setup();
    let complete!: (data: EntryDetailResponse) => void;
    request.mockReturnValueOnce(new Promise<EntryDetailResponse>(resolve => { complete = resolve; }));
    const a = mount();
    const b = mount({ acquisition_id: other.acquisition_id });
    await Promise.all([toggle(a), toggle(b)]);
    expect(request).toHaveBeenCalledTimes(1);
    expect(a.querySelector('[aria-busy="true"]')).not.toBeNull();
    complete(detail());
    await vi.waitFor(() => expect(b.textContent).toContain("另一条路的条件"));
    expect(a.textContent).toContain("先找到信物");
    expect(b.textContent).not.toContain("先找到信物");
    await toggle(mount({}, "v1", new AbortController().signal));
    await toggle(mount({ member_id: "er:weapon:23" }));
    expect(request).toHaveBeenCalledTimes(3);
  });

  it("renders only the selected merchant price, without merging the other row's place", async () => {
    const { mount, request } = setup();
    const shop = {
      acquisition_id: "p10-shop:91:er:weapon:22", acquisition_type: "merchant", game_version: "1.2",
      requirements: [{ currency: "runes", quantity: 400 }], source_refs: [{ source_id: "local_regulation" }],
    };
    request.mockResolvedValue(detail([section([
      { ...shop, acquisition_id: "er-ap:7:91:er:weapon:22", location: "Other village" }, shop,
    ])]));
    const panel = mount({ method: "merchant", acquisition_id: shop.acquisition_id });
    await toggle(panel);
    expect(panel.textContent).toContain("400 卢恩");
    expect(panel.textContent).toContain("商人与出售地点待确认");
    expect(panel.textContent).not.toContain("Other village");
  });

  it("renders ingredients, related entries, and safe English references in a partial section", async () => {
    setLocale("en", false);
    const { mount, request } = setup();
    request.mockResolvedValue(detail([{ ...section([{
      acquisition_id: clue.acquisition_id, acquisition_type: "crafting",
      requirements: [{ entity_id: "er:goods:32", summary_en: "Material × 2" }],
      source_refs: [{ source_id: "detail_recipes" }, { url: "javascript:alert(1)" }],
    }]), availability: "partial" }]));
    const panel = mount({ method: "crafting" });
    await toggle(panel);
    expect(panel.textContent).toContain("Test weapon");
    expect(panel.textContent).toContain("Ingredients");
    expect(panel.textContent).toContain("Material × 2");
    expect(panel.textContent).toContain("Crafting recipes");
    expect(panel.querySelectorAll("a")).toHaveLength(2);
    expect(panel.querySelector(".acquisition-conditions a")?.getAttribute("href")).toContain("er%3Agoods%3A32");
  });

  it("links the recorded quest stage without exposing internal disambiguation tags", async () => {
    const { mount, request } = setup();
    const data = detail([section([{
      acquisition_id: clue.acquisition_id, acquisition_type: "quest_reward",
      earliest_stage: "er:quest:fixture:stage:s2", source_entity_id: "er:npc:31",
      source_refs: [{ source_id: "er_quest_tracker" }],
    }])]);
    data.entry.disambiguation_hint = "EquipParamWeapon row 220";
    request.mockResolvedValue(data);
    const panel = mount({ method: "quest_reward" });
    await toggle(panel);
    expect(panel.querySelector(".acquisition-card a")?.getAttribute("href")).toContain("er%3Anpc%3A31?anchor=");
    expect(panel.textContent).toContain("mhogeveen");
    expect(panel.textContent).not.toMatch(/EquipParam|row 220/);
  });

  it.each([
    ["different build", { ...detail(), build_id: "v2" }],
    ["different dataset", { ...detail(), dataset_id: "other" }],
    ["different member", { ...detail(), entry: { ...detail().entry, entity_id: clue.entity_id } }],
    ["restricted entry", { ...detail(), entry: { ...detail().entry, availability: "restricted" } }],
    ["restricted section", detail([{ ...section(), availability: "restricted_by_profile" }])],
    ["wrong method", detail([section([{ ...first, acquisition_type: "merchant" }])])],
    ["mismatched record member", detail([section([{ ...first, member_id: "er:weapon:23" }])])],
    ["other record at same location", detail([section([other])])],
    ["ambiguous record", detail([section(), section([first])])],
  ])("withholds unbound details for %s", async (_, response) => {
    const { mount, request } = setup();
    request.mockResolvedValue(response);
    const panel = mount();
    await toggle(panel);
    expect(panel.querySelector(".acquisition-card, a")).toBeNull();
    expect(panel.textContent).not.toMatch(/试验武器|信物|另一条路/);
    expect(panel.textContent).toMatch(/暂时无法确认这条线索对应的获取方式|版本不一致/);
  });

  it("does not offer a disclosure for place-level clues or incomplete identities", () => {
    const { mount, request } = setup();
    expect(mount({ source_kind: "place_link" })).toBeNull();
    expect(mount({ acquisition_id: null })).toBeNull();
    expect(mount({ acquisition_id: "row?other" })).toBeNull();
    expect(mount({ evidence_scope: "article" })).toBeNull();
    expect(mount({ member_id: null })).toBeNull();
    expect(request).not.toHaveBeenCalled();
  });

  it("allows an explicit retry after a failed read without replaying the rejection", async () => {
    const { mount, request } = setup();
    request.mockRejectedValueOnce(new Error("sensitive backend detail"));
    const panel = mount();
    await toggle(panel);
    expect(panel.textContent).not.toContain("sensitive");
    panel.querySelector("button")!.focus();
    panel.querySelector("button")!.click();
    await vi.waitFor(() => expect(panel.textContent).toContain("先找到信物"));
    expect(document.activeElement).toBe(panel.querySelector("summary"));
    expect(request).toHaveBeenCalledTimes(2);
  });

  it("keeps the retry focused if a second transient read fails", async () => {
    const { mount, request } = setup();
    const unavailable = new ApiClientError("unavailable", "http", 503);
    request.mockRejectedValueOnce(unavailable).mockRejectedValueOnce(unavailable);
    const panel = mount();
    await toggle(panel);
    const retry = () => panel.querySelector("button");
    retry()!.focus();
    retry()!.click();
    await vi.waitFor(() => expect(retry()).not.toBeNull());
    expect(document.activeElement).toBe(retry());
    retry()!.click();
    await vi.waitFor(() => expect(panel.textContent).toContain("先找到信物"));
    expect(document.activeElement).toBe(panel.querySelector("summary"));
    expect(request).toHaveBeenCalledTimes(3);
  });

  it("does not offer a retry for unavailable access", async () => {
    const { mount, request } = setup();
    request.mockRejectedValueOnce(new ApiClientError("当前无法访问", "http", 403));
    const panel = mount();
    await toggle(panel);
    expect(panel.textContent).toContain("当前无法访问");
    expect(panel.querySelector("button")).toBeNull();
    await toggle(panel);
    await toggle(panel);
    expect(request).toHaveBeenCalledOnce();
  });

  it.each(["abort", "dataset", "close"])("ignores a late response after %s", async reason => {
    const { api, mount, request, controller } = setup();
    let complete!: (data: EntryDetailResponse) => void;
    request.mockReturnValue(new Promise<EntryDetailResponse>(resolve => { complete = resolve; }));
    const panel = mount();
    await toggle(panel);
    if (reason === "abort") controller.abort();
    else if (reason === "dataset") api.setDataset("convergence");
    else await toggle(panel);
    complete(detail());
    await vi.waitFor(() => expect(panel.querySelector("[aria-busy]")).toBeNull());
    expect(panel.querySelector(".acquisition-card")).toBeNull();
    if (reason === "close") {
      await toggle(panel);
      expect(panel.textContent).toContain("先找到信物");
      expect(request).toHaveBeenCalledTimes(1);
    }
  });
});
