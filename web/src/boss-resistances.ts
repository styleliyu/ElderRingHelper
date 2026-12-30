import type { ApiClient } from "./api/client";
import type { DatasetChoice } from "./api/types";
import { matrixFields } from "./api/weapon-matrix";
import {
  bossForms, bossRows, matchesMinimum, restoreControl, saveForm, searchKey, selectedForm, type BossResistanceResponse,
} from "./boss-forms";
import { bossMatchup } from "./boss-matchup";
import { bossWeaponLookup } from "./boss-weapons";
import { element, statusElement, textLink } from "./dom";
import { DAMAGE_TYPES } from "./entry-detail/entry-summary";
import { weaponBossReturn } from "./entry-detail/weapon-boss-links";
import { MECHANIC_LABELS_ZH } from "./i18n";
import { onSearchInput } from "./search/interaction";
import "./boss-resistances.css";

export type { BossResistanceResponse, BossResistanceRow } from "./boss-forms";

export function mountBossResistances(host: HTMLElement, data: BossResistanceResponse, query: URLSearchParams,
  change: (params: URLSearchParams) => void, activeChoice?: DatasetChoice, api?: ApiClient, signal?: AbortSignal): void {
  if (signal?.aborted) return;
  const view = element("section", "boss-resistances");
  const origin = weaponBossReturn(query, data.build_id);
  const creatures = query.getAll("member_type").length === 1 && query.get("member_type") === "creature";
  const rows = bossRows(data, creatures ? "creature" : "boss");
  const heading = element("header");
  const scopes = element("nav", "boss-resistances__scope");
  scopes.setAttribute("aria-label", "抗性记录范围");
  const target = new URLSearchParams();
  if (!creatures) target.set("member_type", "creature");
  origin?.save(target);
  const current = element("span", undefined, creatures ? "其他敌人" : "首领");
  current.setAttribute("aria-current", "page");
  const scopeHref = () => "#/boss-resistances" + (target.size ? "?" + target : "");
  const other = textLink(scopeHref(), creatures ? "首领" : "其他敌人");
  scopes.append(...(creatures ? [other, current] : [current, other]));
  heading.append(element("h1", "page-title", "抗性速查"), origin?.link ?? textLink("#/home", "返回首页"));
  view.append(heading, scopes);
  host.replaceChildren(view);
  if (!rows.length) {
    view.append(element("p", "muted", "暂无可核对的抗性记录。"));
    return;
  }

  const filters = element("div", "boss-resistances__filters");
  const metric = element("select");
  metric.setAttribute("aria-label", "选择伤害减免或异常抗性");
  for (const [label, suffix, keys] of [
    ["伤害减免", "减免", DAMAGE_TYPES], ["异常抗性", "阈值", matrixFields.status_buildup],
  ] as const) {
    const group = element("optgroup");
    group.label = label;
    for (const key of keys) group.append(new Option(MECHANIC_LABELS_ZH[key] + suffix, key));
    metric.append(group);
  }
  const mode = element("select");
  mode.setAttribute("aria-label", "按所选抗性筛选弱点");
  mode.append(new Option("全部记录", ""), new Option("该项最低", "lowest"), new Option("各形态共同最低", "common"));
  const weak = query.get("weak");
  if (query.getAll("weak").length === 1 && (weak === "lowest" || weak === "common")) mode.value = weak;
  const search = element("input");
  search.type = "search";
  search.placeholder = creatures ? "筛选敌人或记录" : "筛选首领或形态";
  search.setAttribute("aria-label", search.placeholder);
  const requested = query.getAll("field").length === 1 ? query.get("field") : null;
  if ([...metric.options].some(option => option.value === requested)) metric.value = requested!;
  search.maxLength = 80;
  search.value = (query.get("q") ?? "").slice(0, search.maxLength);
  let descending = query.get("sort") === "desc";
  let expanded = selectedForm(rows, data.build_id, query, "forms");
  const missingTarget = query.has("forms") && !expanded ? element("p", "muted", "未能定位原记录，请从当前列表选择。") : null;
  filters.append(metric, mode, search);

  const note = element("p", "boss-resistances__note");
  const table = element("table", "boss-resistances__list");
  const header = table.createTHead().insertRow();
  const names = element("th");
  const field = element("th");
  const lowest = element("th", "boss-low");
  names.scope = field.scope = lowest.scope = "col";
  const order = element("button", "text-link");
  order.type = "button";
  order.onclick = () => { descending = !descending; render(); };
  field.append(order);
  header.append(names, lowest, field);
  const body = table.createTBody();
  const empty = statusElement("p", "muted");
  const matchup = bossMatchup(rows, data.build_id, query, remember);
  if (matchup) {
    const action = element("th", "boss-matchup__cell", "对照");
    action.scope = "col";
    header.append(action);
    view.append(matchup.panel);
  }
  if (missingTarget) view.append(missingTarget);
  const results = element("div", "boss-results");
  results.append(filters, note, table, empty);
  view.append(results);
  let active: { key: string; panel: HTMLElement; record: AbortController } | undefined;
  let close: (() => void) | undefined;
  signal?.addEventListener("abort", () => close?.(), { once: true });

  let address = location.href;
  function remember() {
    if (signal?.aborted || location.href !== address) return;
    const params = new URLSearchParams();
    if (creatures) params.set("member_type", "creature");
    if (metric.selectedIndex) params.set("field", metric.value);
    if (mode.value) params.set("weak", mode.value);
    if (descending) params.set("sort", "desc");
    if (search.value) params.set("q", search.value);
    if (expanded) saveForm(params, data.build_id, "forms", expanded);
    matchup?.save(params);
    origin?.save(params);
    change(params);
    address = location.href;
    if (metric.selectedIndex) target.set("field", metric.value);
    else target.delete("field");
    other.href = scopeHref();
  }

  function render() {
    const key = metric.value;
    const status = matrixFields.status_buildup.some(item => item === key);
    const terms = search.value.trim().split(/\s+/u).map(searchKey);
    for (const option of mode.options) {
      option.disabled = !option.selected && !rows.some(row => matchesMinimum(row, key, option.value));
    }
    for (const option of metric.options) {
      option.disabled = !option.selected && !rows.some(row => matchesMinimum(row, option.value, mode.value));
    }
    const eligible = rows.filter(row => matchesMinimum(row, key, mode.value));
    const matches = eligible.filter(row => terms.every(term => row.search.includes(term)))
      .map(row => ({ row, result: row.values.get(key)! }))
      .sort((a, b) => a.result.order - b.result.order
        || ((a.result.value ?? 0) - (b.result.value ?? 0)) * (descending ? -1 : 1));
    lowest.textContent = status ? "最低阈值类型" : "最低减免类型";
    field.setAttribute("aria-sort", descending ? "descending" : "ascending");
    order.textContent = metric.selectedOptions[0]!.text + (descending ? " ↓" : " ↑");
    if (!matches.some(({ row }) => row === expanded)) expanded = undefined;
    if (!expanded || active?.key !== key) close?.();
    matchup?.filter(matches.map(item => item.row));
    remember();
    note.textContent = status ? "仅列初始阈值，不含周目与重复触发的修正。"
      : "基础减免越低，受到的伤害越高。";
    if (mode.value) {
      const group = status ? "初始异常阈值" : "伤害减免";
      const scope = mode.value === "common" ? "所有已确认形态的" : "";
      note.textContent = scope + "该项" + group + "须为同类最低，含并列。缺项或全相同的组不计。";
    }
    if (creatures) note.textContent = "仅列有血条记录的其他敌人。" + note.textContent;
    names.textContent = (creatures ? "敌人与记录" : "首领与形态")
      + (mode.value || search.value.trim() ? " · " + matches.length : "");
    empty.textContent = eligible.length ? "没有找到匹配的记录，请换个名称或清空搜索。" : "该指标暂无符合条件的记录，请换一项抗性或查看全部记录。";
    table.hidden = !matches.length;
    note.hidden = !matches.length && !mode.value;
    empty.hidden = !!matches.length;
    body.replaceChildren();
    for (const { row, result } of matches) {
      const tr = body.insertRow();
      tr.className = "boss-resistances__row";
      tr.dataset.record = row.id;
      const th = element("th");
      th.scope = "row";
      const link = textLink(row.href, row.title, "boss-resistances__name");
      if (row.sub) link.append(" ", element("small", undefined, row.sub));
      const forms = rows.filter(other => other.article === row.article);
      const toggle = element("button", "boss-resistances__toggle",
        forms.length > 1 ? (row.common ? "看形态" : "看记录") : row.baseOnly ? "看抗性" : "看弱点");
      toggle.type = "button";
      toggle.setAttribute("aria-label", [toggle.textContent, row.title, row.sub].filter(Boolean).join(" · "));
      const label = element("div", "boss-resistances__label");
      label.append(link, toggle);
      th.append(label);
      const value = element("td", "boss-resistances__value", result.text);
      if (result.order) value.classList.add("muted");
      const low = status ? row.status : row.damage;
      const types = row.baseOnly || !low.complete ? "—"
        : low.keys.map(key => MECHANIC_LABELS_ZH[key]).join("、") || low.text;
      tr.append(th, element("td", "boss-low", types), value);
      if (matchup) {
        const action = tr.insertCell();
        action.className = "boss-matchup__cell";
        matchup.attach(action, row);
      }
      const detail = body.insertRow();
      detail.id = "boss-forms-" + detail.sectionRowIndex;
      const cell = detail.insertCell();
      cell.colSpan = header.cells.length;
      toggle.setAttribute("aria-controls", detail.id);
      function show(open: boolean) {
        toggle.setAttribute("aria-expanded", String(open));
        detail.hidden = !open;
        if (open) {
          if (!active) {
            const record = new AbortController();
            const panel = bossForms(forms, row, key);
            const lookup = !row.baseOnly && !result.disabled && bossWeaponLookup(activeChoice, row, key, api && {
              api, build: data.build_id, signal: record.signal,
            });
            if (lookup) panel.prepend(lookup);
            active = { key, panel, record };
          }
          cell.replaceChildren(active.panel);
          close = () => {
            active?.record.abort();
            active = undefined;
            show(false);
            close = undefined;
          };
        } else {
          cell.replaceChildren();
        }
      }
      toggle.onclick = () => {
        missingTarget?.remove();
        const open = detail.hidden;
        const top = open ? toggle.getBoundingClientRect().top : undefined;
        close?.();
        expanded = open ? row : undefined;
        if (open) show(true);
        if (top != null) restoreControl(toggle, top > window.innerHeight * .7 ? window.innerHeight / 2 : top);
        remember();
      };
      show(row === expanded);
    }
  }
  metric.addEventListener("change", render);
  mode.addEventListener("change", render);
  onSearchInput(search, render, signal);
  render();

  // One member can be linked from its list row, a sibling's table, and the matchup.
  const sourceOf = (link: HTMLAnchorElement) => link.closest(".boss-matchup") ? "matchup"
    : link.closest(".boss-forms") ? "forms" : "list";
  view.addEventListener("click", event => {
    if (signal?.aborted || event.defaultPrevented || event.button || event.ctrlKey || event.metaKey
      || event.shiftKey || event.altKey || !(event.target instanceof Element)) return;
    const link = event.target.closest<HTMLAnchorElement>("a[href]");
    if (!link || link.target || !table.contains(link) && !matchup?.panel.contains(link)) return;
    const spot = { build: data.build_id, source: location.href, href: link.href, section: sourceOf(link),
      top: link.getBoundingClientRect().top, left: link.closest(".boss-forms__scroll")?.scrollLeft };
    history.replaceState({ ...history.state, bossPosition: spot }, "");
  });
  const spot = history.state?.bossPosition;
  if (spot) {
    const next = { ...history.state };
    delete next.bossPosition;
    history.replaceState(next, "");
  }
  if (!view.isConnected || (document.activeElement !== document.body && document.activeElement?.id !== "main-content")) return;
  if (spot?.build === data.build_id && spot.source === location.href && Number.isFinite(spot.top)) {
    const link = [...view.querySelectorAll<HTMLAnchorElement>("a[href]")].find(item =>
      item.href === spot.href && sourceOf(item) === spot.section && item.offsetHeight);
    if (link) {
      const scroller = link.closest(".boss-forms__scroll");
      if (scroller && Number.isFinite(spot.left)) scroller.scrollLeft = spot.left;
      restoreControl(link, spot.top);
      return;
    }
  }
  if (expanded) {
    const target = body.querySelector<HTMLButtonElement>('button[aria-expanded="true"]');
    target?.focus({ preventScroll: true });
    target?.closest("tr")?.scrollIntoView?.({ block: "start", behavior: "instant" });
  }
}
