import { describe, expect, it, onTestFinished, vi } from "vitest";
import { ApiClient } from "../api/client";
import type { DetailStat, EntryDetailResponse } from "../api/types";
import { panelHistory } from "../entry-reading";
import { entryHash } from "../router";
import { mountEntryDetailPage } from "./page";
import { coatingPicker, projectCoating, type EffectLink } from "./weapon-coating";

const fire = { id: "er:goods:1400", name: "测试油脂", name_en: null,
  coating: { field: "fire", amount: 7, seconds: 20, effect: null } };
const bleed = { id: "er:goods:1540", name: "测试附绳油脂", name_en: null,
  coating: { field: "bleed", amount: 4, seconds: 8, effect: null } };
const source = { source_id: "local_regulation", kind: "fact" as const, game_version: "1.17.1",
  revision: "sha256:" + "a".repeat(64) };

function base(level = 0): DetailStat {
  return {
    game_version: source.game_version, context: "shared", affinity: "standard", upgrade_level: level,
    projection_version: "p10-equipment-v1", source_refs: [source],
    attack_power: { physical: 90, fire: 0 }, status_buildup: { bleed: 11 + level, poison: 2 },
  };
}

describe("附魔数值投影", () => {
  it("只把固定加成计入对应的攻击力或异常累积，不改写原始配置", () => {
    const stat = base();
    expect(projectCoating(stat, fire)).toEqual({
      field: "fire", adjusted: { ...base(), attack_power: { physical: 90, fire: 7 } },
    });
    expect(projectCoating(stat, bleed)).toEqual({
      field: "bleed", adjusted: { ...base(), status_buildup: { bleed: 15, poison: 2 } },
    });
    const fractional = { ...stat, attack_power: { fire: 1.25 } };
    expect(projectCoating(fractional, fire)?.adjusted.attack_power?.fire).toBe(8.25);
    expect(stat).toEqual(base());
  });

  it("缺项、不可用或版本和场景不符时不补造数值", () => {
    const invalid: DetailStat[] = [
      { attack_power: null }, { attack_power: { physical: 10 } }, { attack_power: { fire: null } },
      { attack_power: { fire: NaN } }, { not_applicable_fields: ["attack_power.fire"] },
      { game_version: "other" }, { context: "pvp" },
    ];
    for (const override of invalid) {
      expect(projectCoating({ ...base(), ...override }, fire)).toBeUndefined();
    }
    for (const override of [
      { status_buildup: null }, { status_buildup: { poison: 1 } }, { status_buildup: { bleed: "11" } },
      { status_buildup: { bleed: Infinity } }, { not_applicable_fields: ["status_buildup.bleed"] },
    ]) {
      expect(projectCoating({ ...base(), ...override }, bleed)).toBeUndefined();
    }
  });

  it("无附魔、无定值、未知媒介或非法增量不参与投影", () => {
    const stat = base();
    expect(projectCoating(stat)).toBeUndefined();
    expect(projectCoating(stat, { ...fire, coating: null })).toBeUndefined();
    expect(projectCoating(stat, { ...fire, id: "er:goods:999999" })).toBeUndefined();
    for (const field of [null, "physical", "unknown"]) {
      expect(projectCoating(stat, { ...fire, coating: { ...fire.coating, field } })).toBeUndefined();
    }
    for (const amount of [null, 0, -1, 1.5, NaN, Infinity, Number.MAX_SAFE_INTEGER + 1]) {
      expect(projectCoating(stat, { ...fire, coating: { ...fire.coating, amount } })).toBeUndefined();
    }
  });

  it("异常累积之和超过安全整数范围时不返回失真的预览", () => {
    const stat = { ...base(), status_buildup: { bleed: Number.MAX_SAFE_INTEGER } };
    expect(projectCoating(stat, bleed)).toBeUndefined();
  });

  it.each(["er:goods:4460", "er:goods:6320"])("法术 %s 即使混入油脂字段也不显示固定加成", id => {
    const spell: EffectLink = { ...fire, id, name: "测试法术", coating: { ...fire.coating, effect: "附加效果" } };
    expect(projectCoating(base(), spell)).toBeUndefined();
    const host = document.createElement("div");
    coatingPicker(host, [fire, spell], fire.id, vi.fn());
    const note = host.querySelector(".coating-note")!;
    expect(note.textContent).toContain("+7");
    host.querySelector<HTMLButtonElement>(`button[value="${id}"]`)!.click();
    expect(note.textContent).toContain("附加效果");
    expect(note.textContent).not.toContain("+7");
  });
});

const weapon = "er:weapon:900001";

function detail(level: number): EntryDetailResponse {
  const stat = base(level);
  return {
    schema_version: "entry-detail-v1", profile: "local-full", status: "found", build_id: "build", data_version: "v1",
    entry: { entity_id: weapon, entity_type: "weapon", subcategory: "weapon", detail_kind: "weapon",
      name_zh: "测试武器", is_dlc: false, aliases: [], availability: "available" },
    links: { self: "" },
    sections: [{ kind: "weapon", availability: "available", source_refs: [source],
      context: { context: stat.context, game_version: stat.game_version, affinity: stat.affinity, upgrade_level: level },
      data: { detail_kind: "weapon", equipment_type: "weapon", available_upgrade_levels: [0, 1, 2], stats: [stat] } }],
  };
}

function effects(level: number, links: EffectLink[] = [fire, bleed]) {
  return {
    dataset_id: "eldenring", build_id: "build", entity_id: weapon, availability: "available",
    game_version: source.game_version, context: "shared", affinity: "standard", upgrade_level: level,
    conditions: { member_id: weapon, source_revision: source.revision, can_enchant: true, two_hand: true,
      paired: false, sorcery: false, incantation: false, same_motion: true, skill_id: null, links },
  };
}

async function workshop() {
  const root = document.createElement("main");
  document.body.append(root);
  const url = location.href;
  const state = history.state;
  history.replaceState(null, "", entryHash(weapon));
  const api = new ApiClient({ fetcher: async input => {
    const url = new URL(String(input), location.href);
    if (url.pathname.endsWith("/detail") && url.searchParams.get("include") === "weapon") {
      return Response.json(detail(Number(url.searchParams.get("upgrade_level"))));
    }
    return Response.json({}, { status: 404 });
  } });
  const read = vi.spyOn(api, "weaponEffects").mockImplementation(async (_id, _affinity, level) => effects(level));
  const dispose = mountEntryDetailPage(root, {
    api, initialDetail: detail(0), entityId: weapon, query: new URLSearchParams(), currentUrl: () => location.href,
    navigate: vi.fn(), matrixAvailable: Promise.resolve(true), linksAvailable: Promise.resolve(true),
    panelHistory: (build, id) => panelHistory(root, "eldenring", build, id, history, location),
  });
  onTestFinished(() => {
    dispose();
    root.remove();
    history.replaceState(state, "", url);
  });
  await vi.waitFor(() => expect(root.querySelector(".weapon-workshop .coating-picker")).not.toBeNull());
  root.querySelector<HTMLElement>(".weapon-workshop > summary")!.click();
  const choose = (item?: EffectLink) => {
    const picker = root.querySelector<HTMLDetailsElement>(".coating-picker")!;
    picker.querySelector("summary")!.click();
    picker.querySelector<HTMLButtonElement>(`button[value="${item?.id ?? ""}"]`)!.click();
    expect(picker.open).toBe(false);
    expect(document.activeElement).toBe(picker.querySelector("summary"));
    expect(picker.querySelectorAll('[aria-pressed="true"]')).toHaveLength(1);
    expect(picker.querySelector<HTMLButtonElement>('[aria-pressed="true"]')!.value).toBe(item?.id ?? "");
  };
  const upgrade = (level: number) => {
    const field = root.querySelector<HTMLInputElement>(".weapon-upgrade-selector input")!;
    field.value = String(level);
    field.dispatchEvent(new Event("change", { bubbles: true }));
  };
  const coated = () => [...root.querySelectorAll(".detail-stat.coated")].map(row =>
    [row.querySelector("dt")?.textContent, row.querySelector("dd")?.textContent]);
  const value = (label: string) => [...root.querySelectorAll(".mechanic-list dt")]
    .find(term => term.textContent === label)?.nextElementSibling?.textContent;
  return { root, read, choose, upgrade, coated, value };
}

describe("武器工坊附魔切换", () => {
  it("重复选择不叠加，改用另一种油脂和撤销均从原数值恢复", async () => {
    const { root, read, choose, coated, value } = await workshop();
    choose(fire);
    choose(fire);
    expect(coated()).toEqual([["火", "7"]]);
    choose(bleed);
    expect(coated()).toEqual([["出血", "15 点"]]);
    expect(value("火")).toBe("0");
    expect(root.querySelector(".workshop-coating")?.textContent).toBe(bleed.name);
    expect(root.querySelector(".coating-note")?.textContent).toContain("+4");
    expect(history.state.entryViews.coating).toBe(bleed.id);
    choose();
    expect(coated()).toEqual([]);
    expect(value("出血")).toBe("11 点");
    expect(root.querySelector(".coating-note")?.textContent).toBe("");
    expect(root.querySelector(".workshop-coating")?.textContent).toBe("");
    expect(history.state.entryViews.coating).toBe("");
    expect(read).toHaveBeenCalledTimes(1);
  });

  it("强化时按新配置重算，同名选项缺少数值时不沿用上次增量", async () => {
    const { root, read, choose, upgrade, coated, value } = await workshop();
    choose(bleed);
    upgrade(1);
    await vi.waitFor(() => expect(coated()).toEqual([["出血", "16 点"]]));
    read.mockResolvedValueOnce(effects(2, [{ ...bleed, coating: null }]));
    upgrade(2);
    await vi.waitFor(() => expect(root.querySelector(".weapon-effects")?.getAttribute("aria-label")).toContain("+2"));
    expect(coated()).toEqual([]);
    expect(value("出血")).toBe("13 点");
    expect(root.querySelector(".coating-note")?.textContent).not.toContain("+4");
  });

  it("固定附魔后的数值为基准时，撤销和重选显示相对基准的真实差值", async () => {
    const { root, choose } = await workshop();
    choose(bleed);
    root.querySelector<HTMLButtonElement>(".stat-reference-toggle")!.click();
    expect(root.querySelector(".stat-reference-note")?.textContent).toContain(bleed.name);
    choose();
    expect(root.querySelector(".stat-delta")?.textContent).toBe("−4 点");
    choose(bleed);
    expect(root.querySelector(".stat-delta")).toBeNull();
    expect(root.querySelector(".detail-stat.coated dd")?.textContent).toBe("15 点");
  });

  it("跨配置回包和已经取消的旧请求都不能把附魔带回已确认的页面", async () => {
    const { root, read, choose, upgrade, coated, value } = await workshop();
    choose(bleed);
    let release!: (result: unknown) => void;
    const pending = new Promise<unknown>(resolve => { release = resolve; });
    read.mockReturnValueOnce(pending).mockResolvedValueOnce(effects(1));
    upgrade(1);
    await vi.waitFor(() => expect(read).toHaveBeenCalledTimes(2));
    expect(coated()).toEqual([]);
    expect(value("出血")).toBe("12 点");
    const signal = read.mock.lastCall![3]!;
    upgrade(2);
    const state = () => root.querySelector<HTMLElement>(".weapon-effects")?.dataset.enchant;
    await vi.waitFor(() => expect(state()).toBe("unknown"));
    expect(signal.aborted).toBe(true);
    release(effects(1));
    await pending;
    await Promise.resolve();
    expect(state()).toBe("unknown");
    expect(root.querySelector(".coating-picker")).toBeNull();
    expect(coated()).toEqual([]);
    expect(value("出血")).toBe("13 点");
    expect(history.state.entryViews.coating).toBe(bleed.id);
    const notice = () => root.querySelector(".weapon-effects-notice")!;
    expect(notice().textContent).toContain("附魔已保留，待核实后生效");
    const action = (name: string) => [...notice().querySelectorAll("button")].find(button => button.textContent === name)!;
    action("撤下待核项").click();
    await vi.waitFor(() => expect(notice().textContent).toContain("当前配置资料不足"));
    expect(notice().textContent).not.toContain("待核实后生效");
    expect(read).toHaveBeenCalledTimes(3);
    expect(history.state.entryViews.coating).toBe("");
    action("重试").click();
    await vi.waitFor(() => expect(state()).toBe("allowed"));
    expect(read).toHaveBeenLastCalledWith(weapon, "standard", 2, expect.any(AbortSignal));
    expect(root.querySelector(".coating-picker summary")?.textContent).toBe("不附魔");
    expect(coated()).toEqual([]);
    expect(value("出血")).toBe("13 点");
    expect(history.state.entryViews.coating).toBe("");
  });
});
