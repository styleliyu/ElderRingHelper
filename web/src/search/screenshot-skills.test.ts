import { afterEach, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import { setLocale } from "../i18n";
import { mountScreenshotSkills } from "./screenshot-skills";

const owner = "eldenring", build = "detail-1";

function openPanel(mode: string) {
  const english = mode === "english" || mode === "changed-en";
  if (english) setLocale("en", false);
  const gear = { owner, build, id: "er:weapon:1", type: "weapon", name: english ? "Sword" : "剑" };
  const skill = { owner, build, id: "er:skill:2", type: "skill", name: english ? "Spin" : "旋转" };
  if (mode === "fallback") skill.name = "Spin";
  if (mode === "alias") skill.name = "转身";
  if (mode === "placeholder") skill.name = "未命名词条";
  if (mode === "blank-build") gear.build = skill.build = " ";
  if (mode === "member") gear.id = "er:weapon:101";
  const calls: string[] = [];
  const api = new ApiClient({ fetcher: async (input, init) => {
    const url = new URL(String(input), location.origin);
    const path = decodeURIComponent(url.pathname);
    const id = path.split("/")[3];
    calls.push(path);
    const reply = (data: unknown) => new Response(JSON.stringify(data));
    if (path === "/v1/datasets") return reply({ default: owner, datasets: [{
      id: owner, available: true, api_prefix: "", capabilities: { detail: true, entry_links: true, icon_search: true },
      release: { dataset: owner, game: mode === "foreign" ? "other" : owner, release: "1.16" },
    }] });
    if (path === "/v1/diagnostics") return reply({
      status: "ready", profile: "local-full", capabilities: { detail: true },
      detail: { status: "ready", build_id: gear.build },
    });
    if (path.endsWith("/detail")) {
      const data = fixtureEntryDetail("er:weapon:dark-moon-greatsword");
      const weapon = id === gear.id;
      data.build_id = gear.build;
      if (mode === "absent") delete data.data_version;
      if (mode === "null") data.data_version = null;
      if (mode === "empty") data.data_version = "";
      if (mode === "whitespace") data.data_version = " \t";
      if (mode === "mixed" && weapon) data.data_version = "1.15";
      if (mode === "stale" && !weapon) data.build_id = "old";
      Object.assign(data.entry, {
        entity_id: id, entity_type: weapon ? "weapon" : "skill", aliases: ["转身"],
        name_zh: weapon ? (mode === "changed" ? "刀" : " 剑 ") : ["fallback", "placeholder", "blank"].includes(mode) ? " " : "旋转",
        name_en: weapon ? "Sword" : mode === "changed-en" ? "Cut" : ["placeholder", "blank"].includes(mode) ? null : "Spin",
        availability: mode === "partial" ? "partial" : "available",
      });
      if (mode === "switch" && !weapon) api.setDataset("convergence");
      return reply(data);
    }
    expect(init?.mode).toBe("same-origin");
    const kind = url.searchParams.get("kind"), direction = url.searchParams.get("direction");
    const incoming = direction === "in";
    const binding = {
      edge_id: "edge", weapon_id: "er:weapon:101", skill_id: skill.id, ash_id: "er:gem:3", weapon_type: 3,
      source_kind: "equipment_binding", slot_role: "compatible_candidate", replaceable: true, replacement_basis: "slot",
    };
    const items = kind === "built_in" ? [] : [{
      id: incoming ? "er:weapon:1" : skill.id, entity_type: incoming ? "weapon" : "skill",
      name: incoming ? (mode === "reverse" || mode === "member" ? "主文章" : "剑")
        : mode === "forward" ? "别招" : mode === "fallback" ? "Spin" : "旋转",
      name_en: incoming ? "Sword" : "Spin", weapon_type: incoming ? 3 : null, bindings: [binding],
    }];
    return reply({ dataset_id: owner, build_id: gear.build, entity_id: id, kind, direction,
      availability: items.length ? "available" : "empty", total: items.length, items,
      weapon_types: items.length ? [3] : [], ash_ids: incoming && items.length ? [binding.ash_id] : [], next_cursor: null });
  } });
  const host = document.createElement("main");
  document.body.append(host);
  const view = mountScreenshotSkills(host, {
    canPair: () => true, choose: Object.assign(() => {}, { accepts: () => true }), recipeClient: () => api, clear() {},
  });
  view.sync([{ crop: "框1", target: gear }, { crop: "框2", target: skill }], () => true);
  host.querySelector("details")!.open = true;
  return { host, calls, api, view };
}

afterEach(() => {
  document.body.replaceChildren();
  setLocale("zh", false);
});

it.each(["normal", "english", "fallback", "partial", "member"])("checks both directions for a %s crop", async mode => {
  const { host, calls, view } = openPanel(mode);
  await vi.waitFor(() => expect(host.querySelectorAll("li")).toHaveLength(1));
  expect([...host.querySelectorAll("li a")].map(a => decodeURIComponent(a.getAttribute("href")!).split("?anchor=")[0]))
    .toEqual(["weapon:101", "gem:3", "skill:2"].map(id => expect.stringContaining("#/entry/er:" + id)));
  expect(calls.filter(path => path.endsWith("/links"))).toHaveLength(3);
  view.clear();
});

it.each(["absent", "null", "empty", "whitespace", "mixed", "stale", "blank-build", "foreign", "changed",
  "changed-en", "blank", "placeholder", "alias", "forward", "reverse"])(
  "rejects %s evidence without publishing any screenshot matches", async mode => {
    const { host, calls, view } = openPanel(mode);
    const message = mode === "changed-en" ? "Cannot verify these skills for this edition." : "当前版本无法核实装备与战技。";
    await vi.waitFor(() => expect(host.querySelector("[role=status]")?.textContent).toBe(message));
    expect(host.querySelectorAll("a")).toHaveLength(0);
    if (!["forward", "reverse"].includes(mode)) expect(calls.filter(path => path.endsWith("/links"))).toHaveLength(0);
    view.clear();
  },
);

it("stops before reading links if the originating library changes during detail lookup", async () => {
  const { host, calls, api, view } = openPanel("switch");
  await vi.waitFor(() => expect(api.datasetId).toBe("convergence"));
  await new Promise(resolve => setTimeout(resolve, 0));
  expect(calls.filter(path => path.endsWith("/links"))).toHaveLength(0);
  expect(host.querySelectorAll("a")).toHaveLength(0);
  view.clear();
});
