import { describe, expect, it, onTestFinished, vi } from "vitest";
import { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { DetailSection, SkillRecord, WeaponSkillSlot } from "../api/types";
import { panelHistory } from "../entry-reading";
import { entryHash } from "../router";
import { mountWeaponEffects } from "./weapon-effects";
import { weaponWorkshop } from "./weapon-workshop";
import { validAshList } from "./workshop-plans";

const weapon = "er:weapon:10000000";
const param = { source_id: "local_regulation", kind: "fact" as const, game_version: "1.17.1",
  revision: "sha256:" + "a".repeat(64) };
const skillRef = { ...param, game_version: "exe 2.7.1.0; Steam build 25080141" };
const lion = { id: "er:gem:10000", skill_id: "er:skill:100" };
const step = { id: "er:gem:80100", skill_id: "er:skill:801" };
const original = "er:skill:103";
const grease = { id: "er:goods:1400", name: "测试油脂", name_en: null };

it("战灰列表只接受成对且不重复的战灰和战技，空列表与未知状态分开处理", () => {
  const all = Array.from({ length: 116 }, (_, i) => ({ id: "er:gem:" + (i + 1), skill_id: "er:skill:" + (i + 1) }));
  for (const valid of [[], [lion, step], all]) expect(validAshList(valid)).toBe(true);
  for (const invalid of [
    null, {}, [null], new Array(2), [lion, { ...step, id: lion.id }], [lion, { ...step, skill_id: lion.skill_id }],
    [{ ...lion, id: "er:gem:0" }], [{ ...step, skill_id: "er:skill:12345678901" }], [...all, step],
  ]) expect(validAshList(invalid)).toBe(false);
});

function skill(id: string, name: string): SkillRecord {
  const active = id === original;
  return {
    entity_id: id, canonical_target: id, name_zh: name, classification: "shared",
    binding_kind: active ? "built_in" : "ash_compatible", is_primary: active, is_default: active,
    slot_role: active ? "default_active" : "compatible_candidate", is_replaceable: true,
    compatibility_category: "twinblade", resolution_status: "resolved", source_refs: [{ ...skillRef }],
    linked_weapons: [], reference_values: [],
  };
}

function equipment(affinity: string, level: number, version = param.game_version): DetailSection {
  const context = { game_version: version, context: "shared" as const, affinity, upgrade_level: level };
  const source_refs = [{ ...param, game_version: version }];
  return { kind: "weapon", context, availability: "available", source_refs,
    data: { detail_kind: "weapon", equipment_type: "weapon", stats: [{
      ...context, projection_version: "p10-equipment-v1", source_refs, attack_power: { fire: 0 },
    }] } };
}

function response(affinity = "standard", level = 0, ashes: (typeof lion)[] | null = [lion, step]) {
  return {
    dataset_id: "eldenring", build_id: "fixture-local-full", entity_id: weapon, game_version: param.game_version,
    context: "shared", affinity, upgrade_level: level, availability: "available",
    conditions: { member_id: weapon, source_revision: param.revision, skill_id: original as string | null,
      paired: false, two_hand: true, same_motion: true, can_enchant: true, sorcery: false, incantation: false,
      links: [grease], ashes },
  };
}

function example() {
  const detail = fixtureEntryDetail("er:weapon:dark-moon-greatsword");
  detail.data_version = "fixture-v1";
  Object.assign(detail.entry, { entity_id: weapon, subcategory: "weapon", name_zh: "双头剑", name_en: null, description: null });
  const active = skill(original, "回旋斩");
  const first = skill(lion.skill_id, "狮子斩");
  const slot: WeaponSkillSlot = {
    capacity: 1, state: "resolved", active_source: "default", is_replaceable: true, compatibility_category: "twinblade",
    default_skill: { ...active }, active_skill: { ...active }, compatible_candidates: [skill(step.skill_id, "猎犬步法"), first],
  };
  const section: DetailSection = { kind: "skill", availability: "available", source_refs: [skillRef],
    context: { context: "shared", game_version: skillRef.game_version }, data: { records: [active], active_slot: slot } };
  detail.sections = [equipment("standard", 0), section];
  return { detail, section, slot, first, payload: response() };
}

function mount({ detail, payload } = example(), datasetId = "eldenring") {
  const root = document.createElement("main");
  root.innerHTML = '<section data-section-kind="weapon"><header class="detail-section__header"></header><div class="mechanic-list"></div></section>';
  document.body.append(root);
  const old = { url: location.href, state: history.state };
  history.replaceState(null, "", entryHash(weapon));
  const views = panelHistory(root, datasetId, detail.build_id, weapon, history, location);
  const api = new ApiClient({ datasetId });
  const read = vi.spyOn(api, "weaponEffects").mockResolvedValue(payload);
  const abort = new AbortController();
  onTestFinished(() => {
    abort.abort();
    read.mockRestore();
    root.remove();
    history.replaceState(old.state, "", old.url);
  });
  const { panel } = weaponWorkshop(root.querySelector("section")!, {
    affinity: "standard", affinities: ["standard", "keen"], level: 0, levels: [0, 1],
    variant: null, reference: null, refreshStatus: document.createElement("p"), change: vi.fn(),
  });
  panel!.open = true;
  const controller = mountWeaponEffects(root, { api, detail, views, signal: abort.signal,
    matrixAvailable: Promise.resolve(true), linksAvailable: Promise.resolve(true) });
  const option = (value: string) => root.querySelector<HTMLButtonElement>(`.ash-picker .ash-option[value="${value}"]`);
  const label = () => root.querySelector(".workshop-ash")?.textContent;
  const target = () => root.querySelector<HTMLAnchorElement>(".ash-note a")?.hash.split("?")[0];
  const refresh = (next: ReturnType<typeof response>) => {
    read.mockResolvedValueOnce(next);
    return controller!.update({ ...detail, sections: [equipment(next.affinity, next.upgrade_level)] });
  };
  return { root, read, controller, views, option, label, target, refresh };
}

describe("武器工坊战灰", () => {
  it("按战技成员匹配名称与战灰词条，切换和还原不改写默认槽位", async () => {
    const sample = example();
    const { root, option, label, target, read, views } = mount(sample);
    await vi.waitFor(() => expect(option(lion.id)?.textContent).toContain("狮子斩"));
    expect(option(step.id)?.textContent).toContain("猎犬步法");
    expect(option("")?.textContent).toContain("回旋斩");
    expect(label()).toBe("");
    root.querySelector<HTMLButtonElement>(`.coating-option[value="${grease.id}"]`)!.click();
    option(lion.id)!.click();
    expect(label()).toContain("狮子斩");
    expect(target()).toBe(entryHash(lion.id));
    expect(views.read("ash")).toBe(lion.id);
    option(step.id)!.click();
    expect(label()).toContain("猎犬步法");
    expect(target()).toBe(entryHash(step.id));
    option("")!.click();
    expect(label()).toBe("");
    expect(target()).toBeUndefined();
    expect(option("")?.getAttribute("aria-pressed")).toBe("true");
    expect(views.read("ash")).toBe("");
    expect(sample.slot.active_skill?.entity_id).toBe(original);
    expect(root.querySelector(".workshop-coating")?.textContent).toBe(grease.name);
    expect(read).toHaveBeenCalledTimes(1);
  });

  it("回车按唯一完整名称或唯一筛选结果选择战灰，输入中不抢选", async () => {
    const sample = example();
    for (let i = 1; i <= 9; i++) {
      const id = "er:skill:" + i;
      sample.slot.compatible_candidates.push(skill(id, i === 1 ? "勇猛狮子斩" : "候选" + i));
      sample.payload.conditions.ashes!.push({ id: "er:gem:" + i, skill_id: id });
    }
    const { root, option, label, target } = mount(sample);
    await vi.waitFor(() => expect(option(step.id)).not.toBeNull());
    const picker = root.querySelector<HTMLDetailsElement>(".ash-picker")!;
    const reveal = vi.fn();
    picker.querySelector("summary")!.scrollIntoView = reveal;
    picker.open = true;
    const search = picker.querySelector("input")!;
    const enter = () => search.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
    search.value = "候选";
    search.dispatchEvent(new Event("input"));
    enter();
    expect(label()).toBe("");
    search.value = " 猎犬 ";
    search.dispatchEvent(new Event("input"));
    expect(option(lion.id)?.hidden).toBe(true);
    expect(option(step.id)?.hidden).toBe(false);
    enter();
    expect(label()).toBe("猎犬步法");
    expect(target()).toBe(entryHash(step.id));
    expect(search.value).toBe("");
    expect(option(lion.id)?.hidden).toBe(false);
    expect(document.activeElement).toBe(picker.querySelector("summary"));
    expect(reveal).toHaveBeenCalledExactlyOnceWith({ block: "nearest", behavior: "instant" });
    picker.open = true;
    search.focus();
    search.value = "无匹配的战灰";
    search.dispatchEvent(new Event("input"));
    expect(option(step.id)?.hidden).toBe(true);
    search.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    expect(picker.open).toBe(false);
    expect(document.activeElement).toBe(picker.querySelector("summary"));
    expect(reveal).toHaveBeenCalledTimes(2);
    picker.open = true;
    expect(search.value).toBe("");
    expect(option(step.id)?.hidden).toBe(false);
    expect(option(step.id)?.getAttribute("aria-pressed")).toBe("true");
    expect(label()).toBe("猎犬步法");
    search.value = " 狮子斩 ";
    search.dispatchEvent(new Event("input"));
    expect(option("er:gem:1")?.hidden).toBe(false);
    expect(option(lion.id)?.hidden).toBe(false);
    search.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, isComposing: true }));
    expect(picker.open).toBe(true);
    expect(label()).toBe("猎犬步法");
    enter();
    expect(label()).toBe("狮子斩");
    expect(target()).toBe(entryHash(lion.id));
    expect(picker.open).toBe(false);
    expect(document.activeElement).toBe(picker.querySelector("summary"));
  });

  it("仅在新配置仍允许时保留选择，撤回后切回原配置也不恢复", async () => {
    const { root, option, refresh, label, target, views } = mount();
    await vi.waitFor(() => expect(option(lion.id)).not.toBeNull());
    const previous = option(step.id)!;
    option(lion.id)!.click();
    await refresh(response("keen", 1, [lion]));
    previous.click();
    expect(label()).toContain("狮子斩");
    expect(target()).toBe(entryHash(lion.id));
    expect(option(step.id)).toBeNull();
    await refresh(response("standard", 1, [step]));
    expect(option(step.id)).not.toBeNull();
    expect(label()).toBe("");
    expect(target()).toBeUndefined();
    expect(views.read("ash")).toBe("");
    option(step.id)!.click();
    expect(views.read("ash")).toBe(step.id);
    await refresh(response("keen", 0, []));
    expect(root.querySelector(".ash-picker")).toBeNull();
    expect(root.querySelector(".coating-picker")).not.toBeNull();
    expect(label()).toBe("");
    expect(target()).toBeUndefined();
    expect(views.read("ash")).toBe("");
    await refresh(response());
    expect(option(step.id)).not.toBeNull();
    expect(label()).toBe("");
    expect(target()).toBeUndefined();
  });

  it("战灰资料缺失时保留待核项，重试核实前不生效也不能分享", async () => {
    const { root, option, read, refresh, label, target, views, controller } = mount();
    await vi.waitFor(() => expect(option(step.id)).not.toBeNull());
    option(step.id)!.click();
    expect(controller!.read()?.ash).toBe(step.id);
    await refresh(response("keen", 1, null));
    expect(views.read("ash")).toBe(step.id);
    expect(root.querySelector(".ash-picker")).toBeNull();
    expect(root.querySelector(".coating-picker")).not.toBeNull();
    expect(label()).toBe("");
    expect(target()).toBeUndefined();
    expect(controller!.read()).toBeUndefined();
    expect(controller!.share()).toBeUndefined();
    const notice = root.querySelector(".weapon-effects-notice")!;
    expect(notice.textContent).toContain("战灰已保留，待核实后生效");
    const retry = [...notice.querySelectorAll("button")].find(button => button.textContent === "重试")!;
    read.mockResolvedValueOnce(response("keen", 1, [step]));
    retry.focus();
    retry.click();
    await vi.waitFor(() => expect(label()).toBe("猎犬步法"));
    expect(document.activeElement).toBe(root.querySelector(".weapon-workshop > summary"));
    expect(read).toHaveBeenLastCalledWith(weapon, "keen", 1, expect.any(AbortSignal));
    expect(target()).toBe(entryHash(step.id));
    expect(controller!.read()).toEqual({ id: weapon, affinity: "keen", level: 1, ash: step.id, coating: "" });
    expect(controller!.share()?.get("ash")).toBe(step.id);
    expect(root.querySelector(".weapon-effects-notice")).toBeNull();
  });

  const invalid: [string, (data: ReturnType<typeof example>) => void][] = [
    ["战灰列表为空", ({ payload }) => { payload.conditions.ashes = []; }],
    ["用战技 ID 代替战灰", ({ payload }) => { payload.conditions.ashes = [{ ...lion, id: lion.skill_id }, step]; }],
    ["重复战灰", ({ payload }) => { payload.conditions.ashes = [lion, { ...step, id: lion.id }]; }],
    ["多个战灰共用同一战技", ({ payload }) => { payload.conditions.ashes = [lion, { ...step, skill_id: lion.skill_id }]; }],
    ["重复候选", ({ slot, first }) => slot.compatible_candidates.push(first)],
    ["缺失候选", ({ slot }) => slot.compatible_candidates.pop()],
    ["默认战技不符", ({ payload }) => { payload.conditions.skill_id = "er:skill:104"; }],
    ["槽位默认战技缺失", ({ slot }) => { slot.default_skill = null; }],
    ["缺默认战技", ({ payload }) => { payload.conditions.skill_id = null; }],
    ["固定槽位", ({ slot }) => { slot.is_replaceable = false; }],
    ["战技章节不可读", ({ section }) => { section.availability = "restricted"; }],
    ["缺战技槽位", ({ section }) => { section.data!.active_slot = null; }],
    ["兼容类别不符", ({ first }) => { first.compatibility_category = "dagger"; }],
    ["候选主条不符", ({ first }) => { first.canonical_target = step.skill_id; }],
    ["候选来源版本不符", ({ first }) => { first.source_refs[0]!.game_version = "old"; }],
    ["候选来源修订不符", ({ first }) => { first.source_refs[0]!.revision = "sha256:" + "b".repeat(64); }],
  ];
  it.each(invalid)("%s时不展示部分战灰，保留可用附魔", async (_, change) => {
    const sample = example();
    change(sample);
    const { root } = mount(sample);
    const coating = () => root.querySelector<HTMLButtonElement>(`.coating-option[value="${grease.id}"]`);
    await vi.waitFor(() => expect(coating()).not.toBeNull());
    expect(root.querySelector(".ash-picker")).toBeNull();
    coating()!.click();
    expect(root.querySelector(".workshop-coating")?.textContent).toBe(grease.name);
  });

  it.each([["convergence", "1.17.1"], ["eldenring", "1.16"]])("%s %s 不读取原版当前配置", (dataset, version) => {
    const sample = example();
    sample.detail.sections[0] = equipment("standard", 0, version);
    const { controller, read, root } = mount(sample, dataset);
    expect(controller).toBeUndefined();
    expect(read).not.toHaveBeenCalled();
    expect(root.querySelector(".ash-picker")).toBeNull();
  });
});
