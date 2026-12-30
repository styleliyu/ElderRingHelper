import { afterEach, expect, it, vi } from "vitest";
import { browseRelations, relatedGroup } from "./relation-browser";
import type { ReverseGroup } from "./reverse-links";

const title = "可安装此战灰";
const row = (label: string) => ({ label, href: "#/entry/" + label });
const last: ReverseGroup = { title, total: 5, rows: [row("混种大剑")] };

async function mount(more: NonNullable<ReverseGroup["more"]>) {
  const box = document.createElement("div");
  const status = document.createElement("p");
  const section = relatedGroup({ title, total: 5, rows: ["长剑", "短剑", "刺剑", "双头剑"].map(row), more }, () => true);
  box.append(status, section);
  document.body.append(box);
  await browseRelations(box, status, () => true);
  const input = box.querySelector<HTMLInputElement>(".relation-filter input")!;
  const next = box.querySelector<HTMLButtonElement>(".icon-lookup__more button")!;
  const info = box.querySelector<HTMLElement>(".relation-filter + [role=status]")!;
  return { section, input, next, info };
}

afterEach(() => document.body.replaceChildren());

it("shows one shared workshop condition while keeping every trial addressable and searchable", async () => {
  const box = document.createElement("div");
  const status = document.createElement("p");
  const note = "需右手持武器并满足施法条件";
  const items = ["魔力武器", "结冰武器", "无形刀刃", "黑焰刀刃", "圣律剑刃"].map((label, index) => ({
    ...row(label), note, trial: { href: "#/entry/weapon?coating=" + index, label: "在工坊试配" },
  }));
  const section = relatedGroup({ title: "右手附魔法术 · 厚重 +12", rows: items }, () => true);
  box.append(status, section);
  document.body.append(box);
  await browseRelations(box, status, () => true);
  const input = box.querySelector<HTMLInputElement>(".relation-filter input")!;
  for (const term of ["", "施法条件", "工坊"]) {
    input.value = term;
    input.dispatchEvent(new Event("input"));
    expect(section.querySelectorAll("li")).toHaveLength(4);
    expect(section.querySelector("strong small")?.textContent).toBe(note);
    expect(section.querySelector("li small")).toBeNull();
    const links = [...section.querySelectorAll<HTMLAnchorElement>("li a + a")];
    expect(links.map(a => a.hash)).toEqual(items.slice(0, 4).map(item => item.trial.href));
    expect(links.map(a => a.getAttribute("aria-label"))).toEqual(items.slice(0, 4).map(item => item.label + " · 在工坊试配"));
  }
  input.value = "结冰武器";
  input.dispatchEvent(new Event("input"));
  expect(section.querySelectorAll("li")).toHaveLength(1);
  expect(section.querySelector("li small")?.textContent).toBe(note);
  expect(section.querySelector("strong small")).toBeNull();
});

it("keeps each weapon's affinity on its own row when another configuration appears", async () => {
  const title = "可附魔武器";
  const items = ["短剑", "长剑", "巨剑", "大剑", "匕首"].map((label, index) => ({
    ...row(label), note: (index === 4 ? "厚重" : "普通") + " +0 · 右手武器",
    trial: { href: "#/entry/weapon" + index, label: "在工坊试配" },
  }));
  const section = relatedGroup({ title, total: 5, rows: items.slice(0, 4),
    more: async () => ({ title, total: 5, rows: items.slice(4) }) }, () => true);
  document.body.append(section);
  expect(section.querySelector("strong small")?.textContent).toBe(items[0]!.note);
  section.querySelector("button")!.click();
  await vi.waitFor(() => expect(section.querySelectorAll("li")).toHaveLength(5));
  expect(section.querySelector("strong small")).toBeNull();
  expect([...section.querySelectorAll("li small")].map(node => node.textContent)).toEqual(items.map(item => item.note));
});

it("keeps focus in the relation filter when more links arrive late", async () => {
  let finish!: (group: ReverseGroup) => void;
  const { section, input, next } = await mount(() => new Promise(resolve => { finish = resolve; }));
  next.focus();
  next.click();
  input.focus();
  finish(last);
  await vi.waitFor(() => expect(section.querySelectorAll("li")).toHaveLength(5));
  expect(document.activeElement).toBe(input);
});

it("keeps a failed page reachable by keyboard and advances only after retry succeeds", async () => {
  const load = vi.fn().mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce(last);
  const { section, next } = await mount(load);
  next.focus();
  next.click();
  next.blur();
  await vi.waitFor(() => expect(next.textContent).toContain("重试"));
  expect(document.activeElement).toBe(next);
  expect(section.querySelectorAll("li")).toHaveLength(4);
  next.click();
  await vi.waitFor(() => expect(document.activeElement?.textContent).toBe("混种大剑"));
  expect(next.hidden).toBe(true);
});

it("returns focus to the expanded recipe while retry replaces the error button", async () => {
  const load = vi.fn().mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce({ links: [row("肉片")] });
  const item = { ...row("免疫肉干"), recipe: { id: "er:recipe:123", label: "查看材料", load } };
  const section = relatedGroup({ title: "制作关系", rows: [item] }, () => true);
  document.body.append(section);
  const summary = section.querySelector("summary")!;
  summary.click();
  await vi.waitFor(() => expect(section.querySelector("details button")).not.toBeNull());
  const retry = section.querySelector<HTMLButtonElement>("details button")!;
  retry.focus();
  retry.click();
  expect(document.activeElement).toBe(summary);
  await vi.waitFor(() => expect(section.querySelector("details a")?.textContent).toBe("肉片"));
  expect(load).toHaveBeenCalledTimes(2);
  expect(document.activeElement).toBe(summary);
});

it("rechecks the filter and its partial-results notice together on retry", async () => {
  const load = vi.fn().mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce(last);
  const { section, input, next, info } = await mount(load);
  expect(section.querySelector("strong")?.textContent).toBe(title);
  input.value = "大剑";
  input.dispatchEvent(new Event("input"));
  await vi.waitFor(() => expect(info.textContent).toContain("仅查了已载入"));
  expect(next.textContent).toBe("重试");
  next.click();
  await vi.waitFor(() => expect(info.textContent).toBe(""));
  expect(section.querySelector("li")?.textContent).toBe("混种大剑");
  expect(section.querySelector("strong")?.textContent).toBe(title + " · 1");
  expect(load).toHaveBeenCalledTimes(2);
  expect(next.hidden).toBe(true);
  input.value = "";
  input.dispatchEvent(new Event("input"));
  expect(section.querySelector("strong")?.textContent).toBe(title);
  expect(section.querySelectorAll("li")).toHaveLength(4);
  expect(next.hidden).toBe(false);
});
