import { ApiClient } from "../api/client";
import type { EntryDetailResponse, SkillLinkItem, SkillLinkKind } from "../api/types";
import { datasetReferenceLabel } from "../dataset-selection";
import { element, textLink } from "../dom";
import { getLocale, t } from "../i18n";
import { entryHash, selectionHref } from "../router";
import type { createIconLookup } from "./icon-lookup";
import { equipmentSkillLinks } from "./icon-pair";
import type { verifiedCropItem } from "./icon-saved";
import type { ReverseGroup, ReverseLink } from "./reverse-links";
import { separateSharedAshes, sharedRelations } from "./shared-relations";
import "./screenshot-skills.css";

type Picked = { crop: string; target: NonNullable<ReturnType<typeof verifiedCropItem>> };
type Lookup = Pick<ReturnType<typeof createIconLookup>, "canPair" | "choose" | "recipeClient" | "clear">;
type Group = { owner: string; build: string; equipment: Picked[]; skills: Picked[] };
type Binding = SkillLinkItem["bindings"][number];
type Match = { gear: Picked; skill: Picked; binding: Binding };

function equipmentId(id: string, type: string) {
  return (type === "weapon" || type === "shield") && (/^er:weapon:\d+$/.test(id)
    || (type === "shield" && /^er:shield:\d+$/.test(id)));
}

function groups(picks: readonly Picked[]) {
  const books = new Map<string, Map<string, Picked>>();
  const conflicts = new Set<string>();
  for (const pick of picks) {
    const { owner, build, type, id, name } = pick.target;
    if (!["eldenring", "convergence", "the-hollow-throne"].includes(owner)) continue;
    if (type === "skill" && !/^er:skill:\d+$/.test(id)) {
      conflicts.add(owner);
      continue;
    }
    if (type !== "skill" && !equipmentId(id, type)) continue;
    const items = books.get(owner) ?? new Map<string, Picked>();
    const prior = items.get(id)?.target;
    if (prior && (prior.type !== type || prior.name !== name || prior.build !== build)) conflicts.add(owner);
    if (!prior) items.set(id, pick);
    books.set(owner, items);
  }
  const result: Group[] = [];
  for (const [owner, items] of books) {
    const entries = [...items.values()];
    const build = entries[0]!.target.build;
    if (conflicts.has(owner) || entries.some(item => item.target.build !== build)) continue;
    const equipment = entries.filter(item => item.target.type !== "skill");
    const skills = entries.filter(item => item.target.type === "skill");
    if ((equipment.length && skills.length) || skills.length >= 3) result.push({ owner, build, equipment, skills });
  }
  return result;
}

function reader(lookup: Lookup, owner: string) {
  if (import.meta.env.VITE_API_MODE === "fixture") return;
  try {
    const client = lookup.recipeClient(owner, "skill");
    if (client instanceof ApiClient && client.datasetId === owner) return client.localReader();
  } catch { return; }
}

async function checkLibrary(api: ApiClient, { owner, build }: Group, signal: AbortSignal) {
  if (signal.aborted || api.datasetId !== owner) throw new Error();
  const [registry, state] = await Promise.all([api.datasets(signal), api.diagnostics(signal)]);
  const books = registry.datasets.filter(book => book.id === owner);
  const book = books[0];
  if (signal.aborted || api.datasetId !== owner || registry.default !== "eldenring" || books.length !== 1
    || book?.available !== true || book.api_prefix !== (owner === "eldenring" ? "" : "/datasets/" + owner)
    || (book.release && book.release.dataset !== owner) || book.capabilities?.detail !== true
    || book.capabilities.entry_links !== true || book.capabilities.catalog_names_only === true
    || book.capabilities.icon_search === false || state.status !== "ready" || state.profile !== "local-full"
    || state.capabilities?.detail !== true || state.detail?.status !== "ready" || state.detail.build_id !== build) throw new Error();
}

async function revision(api: ApiClient, { target }: Picked, signal: AbortSignal) {
  const detail = await api.entryDetail<EntryDetailResponse>(target.id, new URLSearchParams(), signal);
  if (signal.aborted || api.datasetId !== target.owner || detail.build_id !== target.build
    || ("dataset_id" in detail && detail.dataset_id !== target.owner) || detail.profile !== "local-full"
    || detail.status !== "found" || detail.schema_version !== "entry-detail-v1" || detail.mod_item
    || detail.entry?.entity_id !== target.id || detail.entry.entity_type !== target.type
    || !["available", "partial"].includes(detail.entry.availability)) throw new Error();
  return detail.data_version;
}

function sameBinding(a: Binding, b: Binding) {
  return a.edge_id === b.edge_id && a.skill_id === b.skill_id && a.weapon_id === b.weapon_id && a.ash_id === b.ash_id
    && a.slot_role === b.slot_role && a.source_kind === b.source_kind && a.weapon_type === b.weapon_type
    && a.replaceable === b.replaceable && a.replacement_basis === b.replacement_basis;
}

async function matches(api: ApiClient, group: Group, signal: AbortSignal, current: () => boolean) {
  await checkLibrary(api, group, signal);
  if (!current()) return;
  const versions = await Promise.all([...group.equipment, ...group.skills].map(item => revision(api, item, signal)));
  if (!current() || new Set(versions).size !== 1) throw new Error();
  const results: Match[] = [];
  const incoming = new Map<string, ReturnType<typeof equipmentSkillLinks>>();
  async function check(gear: Picked, kind: SkillLinkKind) {
    const outgoing = await equipmentSkillLinks(api, gear.target, kind, signal, current);
    for (const skill of group.skills) {
      const item = outgoing.get(skill.target.id);
      if (!item || item.entity_type !== "skill") continue;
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
        results.push({ gear, skill, binding });
        break;
      }
    }
  }
  for (const gear of group.equipment) {
    await check(gear, "built_in");
    await check(gear, "ash_compatible");
  }
  if (!current()) return;
  await checkLibrary(api, group, signal);
  return results;
}

function entryLink(href: string, name: string, current: () => boolean) {
  const a = textLink(href, name);
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  a.onclick = a.onauxclick = (event: Event) => {
    if (!current() || !a.isConnected || a.origin !== location.origin || a.getAttribute("href") !== href) {
      event.preventDefault();
    }
  };
  return a;
}

function label(pick: Picked, others: Picked[]) {
  const name = pick.target.name;
  return others.some(other => other !== pick && other.target.name === name) ? name + "（" + pick.crop + "）" : name;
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
    row.append(link(binding.weapon_id, label(gear, group.equipment) + configuration, "section-skill"),
      binding.ash_id ? link(binding.ash_id, t("可装对应战灰", "Compatible Ash of War"), "section-skill-links")
        : element("span", "", t("自带", "Default")),
      link(binding.skill_id, label(skill, group.skills), "section-skill-links"));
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
  const panel = element("div", "screenshot-skills");
  panel.hidden = true;
  host.append(panel);
  let previous: readonly Picked[] | undefined;
  const cleanups: (() => void)[] = [];
  function clear() {
    previous = undefined;
    for (const cleanup of cleanups.splice(0)) cleanup();
    panel.replaceChildren();
    panel.hidden = true;
  }
  function sync(picks: readonly Picked[], valid: () => boolean) {
    if (previous === picks) return;
    clear();
    previous = picks;
    for (const group of groups(picks)) {
      const api = reader(lookup, group.owner);
      if (!api) continue;
      if (group.skills.length >= 3) append(group, api, true);
      if (group.equipment.length) append(group, api, false);
    }

    function append(group: Group, api: ApiClient, shared: boolean) {
      const { owner, equipment, skills } = group;
      const allowed = () => lookup.canPair(owner, "skill")
        && (shared || equipment.every(item => lookup.choose.accepts(owner, item.target.type)));
      if (!allowed()) return;
      const area = element("details");
      const title = datasetReferenceLabel(owner) + (shared
        ? t(` · 查 ${skills.length} 项战技的共同武器`, ` · Weapons for all ${skills.length} skills`)
        : t(` · 查 ${equipment.length} 件装备与 ${skills.length} 项战技`,
          ` · Check equipment (${equipment.length}) and skills (${skills.length})`));
      const status = element("div", "muted");
      status.setAttribute("role", "status");
      const body = element("div");
      area.append(element("summary", "", title), status, body);
      panel.append(area);
      panel.hidden = false;
      let request: AbortController | undefined;
      const stop = () => {
        request?.abort();
        request = undefined;
        status.textContent = "";
        body.replaceChildren();
      };
      cleanups.push(() => { area.ontoggle = null; stop(); });
      area.ontoggle = () => {
        stop();
        if (!area.open || !valid() || !allowed()) return;
        lookup.clear();
        const locale = getLocale();
        const { signal } = request = new AbortController();
        const current = () => !signal.aborted && area.open && area.isConnected && !panel.hidden
          && api.datasetId === owner && locale === getLocale() && valid() && allowed();
        function failed() {
          if (!current()) return;
          status.textContent = t("资料不全或版本已变，暂时无法核实装备与战技。", "Could not verify these skills for this edition.");
          request?.abort();
        }
        if (shared) {
          const names = skills.map(item => label(item, skills)).join(t("、", ", "));
          status.textContent = t(`正在核对可装武器 · ${names}`, `Checking compatible weapons · ${names}`);
          const targets = skills.map(({ target, crop }) => ({ ...target, crop }));
          const href = (id: string) => selectionHref(owner, [owner], entryHash(id));
          void sharedRelations(targets, api, signal, href).then(result => {
            if (!current()) return;
            const count = result.rows.length;
            if (!count) {
              status.textContent = t(`已收录的武器中，没有同一配置能分别装上这些战技 · ${names}`,
                `No recorded weapon configuration accepts each of these skills · ${names}`);
              return;
            }
            status.textContent = t(`共 ${count} 把武器，每把可任选下列一种战灰。点名称另页查看。`,
              `${count} weapons. Each takes one of the listed Ashes at a time. Links open in a new tab.`);
            body.append(weaponResults(result, current));
          }).catch(failed);
          return;
        }
        status.textContent = t("正在核对自带战技与可装战灰…", "Checking default skills and compatible Ashes…");
        void matches(api, group, signal, current).then(rows => {
          if (!current() || !rows) return;
          if (!rows.length) {
            status.textContent = t("暂未核实这些组合，能否安装仍需在游戏内确认。",
              "No verified matches yet. Check compatibility in game.");
            return;
          }
          status.textContent = t("可装不代表已装，未列出的组合仍待核实。点名称另页查看。",
            "Only verified configurations are listed. Compatible Ashes may not be equipped. Links open in a new tab.");
          body.append(results(group, rows, current));
        }).catch(failed);
      };
    }
  }
  return { sync, clear };
}
