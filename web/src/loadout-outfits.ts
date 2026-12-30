import { button, element, statusElement } from "./dom";
import { equipmentId, readHandPlanKey } from "./saved-loadout-plans";
import "./loadout-outfits.css";

type Gear = ReadonlyMap<string, string>;
type Outfit = { name: string; gear: Gear };

export interface LoadoutOutfitOptions {
  build: string;
  signal: AbortSignal;
  names: ReadonlyMap<string, string>;
  current(): Gear;
  active(): boolean;
  label(key: string): string | undefined;
  check(gear: Gear): boolean | string | undefined;
  preview(gear: Gear | undefined): void;
  apply(gear: Map<string, string>): void;
  emptied(receipt: string): void;
}

const nameLimit = 32;
const normalized = (name: string) => name.normalize("NFKC").trim().replace(/\s+/g, " ").toLowerCase();
const validName = (name: unknown): name is string => typeof name === "string" && name.length <= nameLimit
  && name === name.trim() && !!normalized(name) && !/[\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069]/.test(name);
const same = (a: Gear, b: Gear) => a.size === b.size && [...a].every(([slot, key]) => b.get(slot) === key);

// Only canonical equipment keys round-trip. A workshop URL with extra fields cannot carry character data here.
function validKey(slot: string, key: string, build: string) {
  if (/^(head|body|arms|legs)$/.test(slot)) return /^er:protector:\d{1,10}$/.test(key);
  if (/^charm[1-4]$/.test(slot)) return /^er:accessory:\d{1,10}$/.test(key);
  return /^(left|right)[1-3]$/.test(slot) && (/^er:weapon:\d{1,10}$/.test(key) || !!readHandPlanKey(key, build));
}

function validGear(gear: Gear, build: string) {
  const seen = new Set<string>();
  for (const [slot, key] of gear) {
    if (typeof key !== "string" || key.length > 256 || !validKey(slot, key, build) || seen.has(equipmentId(key))) return false;
    seen.add(equipmentId(key));
  }
  return gear.size > 0;
}

function readOutfits(raw: string | null, build: string): Outfit[] {
  if (raw === null) return [];
  const data = JSON.parse(raw);
  if (data?.build !== build || !Array.isArray(data.outfits)) throw new Error();
  const used = new Set<string>();
  const outfits: Outfit[] = [];
  for (const item of data.outfits) {
    if (!validName(item?.name) || used.has(normalized(item.name))
      || !item.gear || typeof item.gear !== "object" || Array.isArray(item.gear)) throw new Error();
    const gear = new Map(Object.entries<string>(item.gear));
    if (!validGear(gear, build)) throw new Error();
    used.add(normalized(item.name));
    outfits.push({ name: item.name, gear });
  }
  return outfits;
}

export function loadoutOutfits(options: LoadoutOutfitOptions, restore?: Outfit) {
  const { build, signal, names } = options;
  const key = "elden-rag:outfits:v1:eldenring:" + encodeURIComponent(build);
  const active = () => !signal.aborted && !!build.trim() && options.active();
  const panel = element("details", "loadout-outfits");
  const summary = element("summary", "", "本机配装");
  const selector = element("select");
  selector.setAttribute("aria-label", "选择已存配装");
  const create = element("form", "loadout-outfits__form");
  const manage = element("details", "loadout-outfits__manage");
  const edit = element("form", "loadout-outfits__form");
  const remove = button("删除", undefined, "text-link");
  const confirm = element("div", "loadout-outfits__form");
  const prompt = element("span");
  const erase = button("确认删除");
  const keep = button("取消", undefined, "text-link");
  const target = element("div", "loadout-outfits__target");
  const table = element("table");
  const header = table.createTHead().insertRow();
  for (const title of ["部位", "当前", "换装后"]) {
    const th = element("th", undefined, title);
    th.scope = "col";
    header.append(th);
  }
  const rows = table.createTBody();
  const actions = element("div", "loadout-outfits__form");
  const use = button("换用这套");
  const hint = statusElement("small", "muted");
  const status = statusElement("div", "loadout-outfits__status");
  function formInput(form: HTMLFormElement, placeholder: string, title: string) {
    const input = element("input");
    input.placeholder = placeholder;
    input.setAttribute("aria-label", placeholder);
    input.maxLength = nameLimit;
    input.autocomplete = "off";
    const submit = button(title);
    submit.type = "submit";
    form.append(input, submit);
    return { input, submit };
  }
  const save = formInput(create, "配装名称", "保存当前搭配");
  const rename = formInput(edit, "新名称", "改名");
  edit.append(remove);
  confirm.append(prompt, erase, keep);
  manage.append(element("summary", "", "改名或删除"), edit, confirm);
  actions.append(use, hint);
  target.append(table, actions, manage);
  panel.append(summary, selector, create, target, status);
  panel.hidden = true;

  let outfits: Outfit[] = [];
  let selected: Outfit | undefined;
  let loaded: string | null | undefined;
  let blocked = false;
  let checking = false;
  const taken = (name: string, except?: Outfit) =>
    outfits.some(item => item !== except && normalized(item.name) === normalized(name));

  function safetyCopy(current: Gear): Outfit | undefined {
    if (!current.size || outfits.some(item => same(item.gear, current))) return;
    let i = 1;
    while (taken("换装前 " + i)) i++;
    return { name: "换装前 " + i, gear: new Map(current) };
  }

  function issue(gear: Gear) {
    if (!validGear(gear, build)) return "有装备暂不可用";
    const result = options.check(gear);
    if (result === undefined) return "正在核对装备…";
    if (result !== true) return result || "有装备暂不可用";
    return [...gear.values()].every(id => options.label(id)) ? "" : "装备名称暂不可用";
  }

  function draw() {
    if (!active()) { panel.hidden = true; return; }
    const current = options.current();
    panel.hidden = !current.size && !outfits.length && !blocked;
    create.hidden = blocked || !!selected || !current.size;
    selector.hidden = blocked || !outfits.length;
    target.hidden = !selected;
    if (!panel.open || blocked) return;
    const currentIssue = current.size ? issue(current) : "";
    save.submit.disabled = !!currentIssue;
    if (!selected) {
      if (currentIssue) status.textContent = currentIssue;
      else if (checking) status.textContent = "";
      checking = !!currentIssue;
      return;
    }
    rows.replaceChildren();
    const problem = issue(selected.gear) || currentIssue;
    const unchanged = same(current, selected.gear);
    if (!problem) for (const [slot, title] of names) {
      const old = current.get(slot), next = selected.gear.get(slot);
      if (old === next) continue;
      const tr = rows.insertRow();
      const th = element("th", "", title);
      th.scope = "row";
      tr.append(th);
      tr.insertCell().textContent = old ? options.label(old)! : "—";
      tr.insertCell().textContent = next ? options.label(next)! : "卸下";
    }
    table.hidden = !rows.rows.length;
    use.disabled = !!problem || unchanged;
    use.hidden = unchanged;
    const copy = safetyCopy(current);
    hint.textContent = problem || (unchanged ? "与当前搭配相同"
      : copy ? "当前搭配将保留为「" + copy.name + "」" : "");
  }

  function choose(next?: Outfit) {
    const previous = selected;
    selected = next;
    selector.value = next?.name ?? "";
    manage.open = false;
    confirm.hidden = true;
    edit.hidden = false;
    rename.input.value = next?.name ?? "";
    status.textContent = "";
    if (previous !== next && !signal.aborted) options.preview(next && new Map(next.gear));
    draw();
  }

  function list() {
    selector.replaceChildren(new Option("当前搭配", ""));
    for (const item of outfits) selector.append(new Option(item.name + " · " + item.gear.size + " 件", item.name));
    if (selected && outfits.includes(selected)) selector.value = selected.name;
  }

  function load() {
    try {
      const raw = localStorage.getItem(key);
      if (raw === loaded && !blocked) return draw();
      outfits = readOutfits(raw, build);
      loaded = raw;
      blocked = false;
    } catch {
      outfits = [];
      blocked = true;
    }
    const previous = selected ?? restore;
    restore = undefined;
    const kept = previous && outfits.find(item => item.name === previous.name && same(item.gear, previous.gear));
    if (kept && selected) selected = kept;
    list();
    if (kept) return selected ? draw() : choose(kept);
    const focus = target.contains(document.activeElement);
    choose();
    if (blocked) status.textContent = "暂时无法读取本机配装。";
    else if (previous) status.textContent = "本机配装已更新，请重新选择。";
    if (focus && !panel.hidden) {
      (blocked ? summary : selector.hidden ? save.input : selector).focus();
      status.scrollIntoView?.({ block: "nearest" });
    }
  }

  function refresh() {
    if (!active()) {
      panel.hidden = true;
      cancel();
      return;
    }
    if (loaded === undefined && !blocked) load();
    else draw();
  }

  function currentList() {
    if (!active() || !panel.open || blocked) return false;
    try {
      if (localStorage.getItem(key) === loaded) return true;
    } catch {
      status.textContent = "暂时无法读取本机配装。";
      return false;
    }
    load();
    if (!blocked) status.textContent = "本机配装已更新，请重新选择。";
    return false;
  }

  function write(next: Outfit[]) {
    if (!currentList()) return false;
    const raw = JSON.stringify({ build, outfits: next.map(item => ({
      name: item.name, gear: Object.fromEntries(item.gear),
    })) });
    try {
      if (next.length) localStorage.setItem(key, raw);
      else localStorage.removeItem(key);
    } catch {
      status.textContent = "本机保存失败，当前搭配未变。";
      return false;
    }
    loaded = next.length ? raw : null;
    outfits = next;
    list();
    return true;
  }

  function nameFor(input: HTMLInputElement, except?: Outfit) {
    const name = input.value.trim();
    if (validName(name) && !taken(name, except)) return name;
    status.textContent = validName(name) ? "已有同名配装，请换个名称。" : "请输入配装名称。";
    input.select();
  }

  create.onsubmit = event => {
    event.preventDefault();
    if (create.hidden || !currentList()) return;
    const gear = new Map(options.current());
    const name = nameFor(save.input);
    if (!name || !gear.size) return;
    const problem = issue(gear);
    if (problem) { status.textContent = problem; return; }
    if (!write([{ name, gear }, ...outfits])) return;
    save.input.value = "";
    draw();
    status.textContent = "已保存「" + name + "」";
  };
  selector.onchange = () => {
    if (currentList()) choose(outfits.find(item => item.name === selector.value));
  };
  edit.onsubmit = event => {
    event.preventDefault();
    if (edit.hidden || !manage.open || !selected || !currentList()) return;
    const name = nameFor(rename.input, selected);
    if (!name) return;
    const renamed = { ...selected, name };
    if (!write(outfits.map(item => item === selected ? renamed : item))) return;
    selected = renamed;
    selector.value = name;
    manage.open = false;
    status.textContent = "";
    draw();
    selector.focus();
  };
  manage.ontoggle = () => {
    if (manage.open) return edit.scrollIntoView?.({ block: "nearest" });
    if (selected) status.textContent = "";
    edit.hidden = false;
    confirm.hidden = true;
    rename.input.value = selected?.name ?? "";
  };
  remove.onclick = () => {
    if (!selected || !currentList()) return;
    status.textContent = "";
    prompt.textContent = "删除「" + selected.name + "」？";
    edit.hidden = true;
    confirm.hidden = false;
    keep.focus();
  };
  keep.onclick = () => {
    edit.hidden = false;
    confirm.hidden = true;
    remove.focus();
  };
  manage.onkeydown = event => {
    if (event.key !== "Escape" || event.isComposing || !manage.open) return;
    event.preventDefault();
    if (!confirm.hidden) keep.click();
    else {
      manage.open = false;
      manage.querySelector("summary")!.focus();
    }
  };
  erase.onclick = () => {
    if (confirm.hidden || !manage.open || !selected || !currentList()) return;
    if (!write(outfits.filter(item => item !== selected))) return;
    choose();
    const receipt = "已删除配装";
    if (panel.hidden) return options.emptied(receipt);
    status.textContent = receipt;
    (selector.hidden ? save.input : selector).focus();
  };
  use.onclick = () => {
    if (!selected || !currentList()) return;
    const current = options.current(), next = selected;
    if (issue(next.gear) || (current.size && issue(current)) || same(current, next.gear)) return draw();
    const copy = safetyCopy(current);
    if (copy && !write([copy, ...outfits])) return;
    options.apply(new Map(next.gear));
    if (!active() || !same(next.gear, options.current())) {
      status.textContent = "未能更换，请重新选择。";
      return;
    }
    choose();
    status.textContent = "已换用「" + next.name + "」";
    selector.focus();
  };

  function cancel() {
    if (selected) choose();
  }
  panel.ontoggle = () => {
    if (!panel.open) {
      cancel();
      status.textContent = "";
    } else if (active()) load();
  };
  window.addEventListener("storage", event => {
    if (event.key !== key && event.key !== null) return;
    loaded = undefined;
    blocked = false;
    if (active()) load();
  }, { signal });
  return { panel, selector, refresh, cancel, get preview() { return panel.open ? selected : undefined; } };
}
