import type { ApiClient } from "../api/client";
import type { EntryDetailResponse, SkillLinkItem, SkillLinkKind } from "../api/types";
import { datasetReferenceLabel } from "../dataset-selection";
import { element } from "../dom";
import { displayEntryNames, t } from "../i18n";
import { entryHash, selectionHref } from "../router";
import type { createIconLookup } from "./icon-lookup";
import { equipmentSkillLinks, readRelationGroup } from "./icon-pair";
import { cropLabel, cropLibrary, entryLink, groupedCrops, mountCropSections, showCropLinks, type CropLookup, type Picked } from "./screenshot-results";
import type { ReverseGroup, ReverseLink } from "./reverse-links";
import { checkRelationLibrary, separateSharedAshes, sharedRelations, verifiedRelationEntry } from "./shared-relations";
import "./screenshot-skills.css";

type Lookup = CropLookup & Pick<ReturnType<typeof createIconLookup>, "choose">;
type Group = { owner: string; equipment: Picked[]; skills: Picked[] };
type Binding = SkillLinkItem["bindings"][number];
type Match = { gear: Picked; skill: Picked; binding: Binding };

function equipmentId(id: string, type: string) {
  return (type === "weapon" || type === "shield") && (/^er:weapon:\d+$/.test(id)
    || (type === "shield" && /^er:shield:\d+$/.test(id)));
}

async function revision(api: ApiClient, { target, crop }: Picked, signal: AbortSignal) {
  const detail = await api.entryDetail<EntryDetailResponse>(target.id, new URLSearchParams(), signal);
  if (signal.aborted || api.datasetId !== target.owner) throw new Error();
  return verifiedRelationEntry({ ...target, crop }, detail).revision;
}

function sameBinding(a: Binding, b: Binding) {
  return a.edge_id === b.edge_id && a.skill_id === b.skill_id && a.weapon_id === b.weapon_id && a.ash_id === b.ash_id
    && a.slot_role === b.slot_role && a.source_kind === b.source_kind && a.weapon_type === b.weapon_type
    && a.replaceable === b.replaceable && a.replacement_basis === b.replacement_basis;
}

async function matches(source: ApiClient, group: Group, signal: AbortSignal, current: () => boolean) {
  const api = source.localReader();
  if (!api || !current()) throw new Error();
  const first = group.skills[0]!;
  const checkEdition = () => checkRelationLibrary(api, { ...first.target, crop: first.crop }, signal);
  await checkEdition();
  if (!current()) return;
  const versions = await Promise.all([...group.equipment, ...group.skills].map(item => revision(api, item, signal)));
  if (!current() || new Set(versions).size !== 1) throw new Error();
  const results: Match[] = [];
  const incoming = new Map<string, ReturnType<typeof equipmentSkillLinks>>();
  const check = async (gear: Picked, kind: SkillLinkKind) => {
    const outgoing = await equipmentSkillLinks(api, gear.target, kind, signal, current);
    for (const skill of group.skills) {
      const item = outgoing.get(skill.target.id);
      if (!item || item.entity_type !== "skill") continue;
      if (displayEntryNames(item.name, item.name_en).primary !== skill.target.name) throw new Error();
      const candidates = item.bindings.filter(b => b.source_kind === "equipment_binding"
        && b.skill_id === skill.target.id && equipmentId(b.weapon_id, gear.target.type)
        && (kind === "built_in" ? b.slot_role === "default_active" && b.ash_id === null
          : b.slot_role === "compatible_candidate" && b.replaceable && b.replacement_basis === "slot"
            && !!b.ash_id && /^er:gem:\d+$/.test(b.ash_id)));
      // A main article may cover several configurations. Prefer the exact pick and link only the proven member.
      candidates.sort((a, b) => Number(b.weapon_id === gear.target.id) - Number(a.weapon_id === gear.target.id));
      for (const binding of candidates) {
        const key = JSON.stringify([skill.target.id, kind, binding.weapon_type]);
        let read = incoming.get(key);
        if (!read) {
          read = equipmentSkillLinks(api, skill.target, kind, signal, current, binding.weapon_type ?? undefined);
          incoming.set(key, read);
        }
        const reverse = await read;
        if (!current()) return;
        const owners = [...reverse.values()].filter(row => row.entity_type === gear.target.type && equipmentId(row.id, row.entity_type)
          && (row.id === gear.target.id || binding.weapon_id === gear.target.id)
          && row.bindings.some(other => sameBinding(binding, other)));
        if (owners.length !== 1) continue;
        const article = owners[0]!;
        if (article.id === gear.target.id && displayEntryNames(article.name, article.name_en).primary !== gear.target.name) throw new Error();
        results.push({ gear, skill, binding });
        break;
      }
    }
  };
  for (const gear of group.equipment) {
    await check(gear, "built_in");
    await check(gear, "ash_compatible");
  }
  if (!current()) return;
  await checkEdition();
  return results;
}

function results(group: Group, rows: Match[], current: () => boolean) {
  const list = element("ul");
  function link(id: string, name: string, anchor: string) {
    const href = selectionHref(group.owner, [group.owner], entryHash(id) + "?anchor=" + anchor);
    return entryLink(href, name, current);
  }
  for (const { gear, skill, binding } of rows) {
    const row = element("li");
    const configuration = binding.weapon_id === gear.target.id ? "" : t(" · 其中一项配置", " · One configuration");
    row.append(link(binding.weapon_id, cropLabel(gear, group.equipment) + configuration, "section-skill"),
      binding.ash_id ? link(binding.ash_id, t("可装对应战灰", "Compatible Ash of War"), "section-skill-links")
        : element("span", "", t("自带", "Default")),
      link(binding.skill_id, cropLabel(skill, group.skills), "section-skill-links"));
    list.append(row);
  }
  return list;
}

function weaponResults(group: ReverseGroup, current: () => boolean) {
  const body = element("div");
  function ashes(links: ReverseLink[]) {
    const row = element("div", "screenshot-skills__ashes");
    for (const { href, label } of links) row.append(entryLink(href, label, current));
    return row;
  }
  const shared = separateSharedAshes(group);
  if (shared.length) body.append(ashes(shared));
  const list = element("ul", "screenshot-skills__weapons");
  for (const { href, label, note, related } of group.rows) {
    const row = element("li");
    row.append(entryLink(href, label, current));
    if (note) row.append(element("span", "muted", note));
    if (related?.length) row.append(ashes(related));
    list.append(row);
  }
  body.append(list);
  return body;
}

export function mountScreenshotSkills(host: HTMLElement, lookup: Lookup) {
  return mountCropSections(host, "screenshot-skills", lookup, (picks, add) => {
    const books = groupedCrops(picks, item => item.type === "skill" || equipmentId(item.id, item.type));
    for (const [owner, entries] of books) {
      const skills = entries.filter(item => item.target.type === "skill");
      if (!skills.length || skills.some(item => !/^er:skill:\d+$/.test(item.target.id))) continue;
      const equipment = entries.filter(item => item.target.type !== "skill");
      const api = cropLibrary(lookup, owner, "skill");
      if (!api) continue;
      const selection = api.selectionSignal;
      const allowed = () => !selection.aborted && api.datasetId === owner && lookup.canPair(owner, "skill");
      const unavailable = t("当前版本无法核实装备与战技。", "Cannot verify these skills for this edition.");
      if (skills.length >= 3) add({
        title: datasetReferenceLabel(owner) + t(" · 查所选战技的共同武器", " · Weapons for all selected skills"),
        allowed, unavailable,
        async read(status, body, signal, current) {
          const names = skills.map(item => cropLabel(item, skills)).join(t("、", ", "));
          status.textContent = t(`正在核对可装武器 · ${names}`, `Checking compatible weapons · ${names}`);
          const targets = skills.map(({ target, crop }) => ({ ...target, crop }));
          const href = (id: string) => selectionHref(owner, [owner], entryHash(id));
          const result = await sharedRelations(targets, api, signal, href);
          if (!current()) return;
          const count = result.rows.length;
          if (!count) {
            status.textContent = t(`已收录的武器中，没有同一配置能分别装上这些战技 · ${names}`,
              `No recorded weapon configuration accepts each of these skills · ${names}`);
            return;
          }
          status.textContent = t(`共 ${count} 把武器，每把可任选一种战灰。`,
            `${count} weapons. Choose one Ash per weapon.`);
          body.append(weaponResults(result, current));
        },
      });
      if (equipment.length) add({
        title: datasetReferenceLabel(owner) + t(" · 核对装备与战技", " · Check equipment and skills"),
        allowed: () => allowed() && equipment.every(item => lookup.choose.accepts(owner, item.target.type)),
        unavailable,
        async read(status, body, signal, current) {
          status.textContent = t("正在核对自带战技与可装战灰…", "Checking default skills and compatible Ashes…");
          const group = { owner, skills, equipment };
          const rows = await readRelationGroup(signal, active => matches(api, group, active, current));
          if (!current() || !rows) return;
          if (!rows.length) {
            status.textContent = t("暂未核实这些组合，能否安装仍需在游戏内确认。",
              "No verified matches yet. Check compatibility in game.");
            return;
          }
          showCropLinks(status, body, results(group, rows, current));
        },
      });
    }
  });
}
