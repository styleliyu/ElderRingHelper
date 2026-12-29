import { datasetReferenceLabel } from "../dataset-selection";
import { element, textLink } from "../dom";
import { getLocale, t } from "../i18n";
import { entryHash, selectionHref } from "../router";
import type { createIconLookup } from "./icon-lookup";
import type { verifiedCropItem } from "./icon-saved";
import type { ReverseRow } from "./reverse-links";
import { canReadShared, sharedRelations } from "./shared-relations";

type Picked = { crop: string; target: NonNullable<ReturnType<typeof verifiedCropItem>> };
type Lookup = Pick<ReturnType<typeof createIconLookup>, "canPair" | "recipeClient" | "clear">;

function groups(picks: readonly Picked[], lookup: Lookup) {
  const books = new Map<string, Map<string, Picked>>();
  const conflicts = new Set<string>();
  for (const pick of picks) {
    const { owner, type, id, name, build } = pick.target;
    if (type !== "material" || !lookup.canPair(owner, type) || owner.endsWith("-guide")) continue;
    const materials = books.get(owner) ?? new Map<string, Picked>();
    const prior = materials.get(id);
    if (prior && (prior.target.name !== name || prior.target.build !== build)) conflicts.add(owner);
    if (!prior) materials.set(id, pick);
    books.set(owner, materials);
  }
  return [...books].filter(([owner, items]) => !conflicts.has(owner) && items.size >= 3
    && new Set([...items.values()].map(item => item.target.build)).size === 1);
}

function localClient(owner: string, lookup: Lookup) {
  try {
    const client = lookup.recipeClient(owner);
    if (client && canReadShared(client, owner)) return client;
  } catch { return; }
}

function label(pick: Picked, materials: Map<string, Picked>) {
  const name = pick.target.name;
  return [...materials.values()].some(other => other !== pick && other.target.name === name)
    ? name + "（" + pick.crop + "）" : name;
}

function result({ href, label, note }: ReverseRow, current: () => boolean) {
  const row = element("li");
  const product = textLink(href, label);
  product.target = "_blank";
  product.rel = "noopener noreferrer";
  product.onclick = product.onauxclick = (event: Event) => {
    if (!current() || !product.isConnected || product.origin !== location.origin || product.getAttribute("href") !== href) {
      event.preventDefault();
    }
  };
  row.append(product, element("div", "", note));
  return row;
}

export function mountScreenshotRecipes(host: HTMLElement, lookup: Lookup) {
  const panel = element("div", "screenshot-review__recipes");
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
    for (const [owner, materials] of groups(picks, lookup)) {
      const api = localClient(owner, lookup);
      if (!api) continue;
      const area = element("details");
      const count = materials.size;
      const title = datasetReferenceLabel(owner) + t(` · 查这 ${count} 种材料的共同配方`, ` · Recipes using all ${count} ingredients`);
      const summary = element("summary", "", title);
      const names = element("div");
      const status = element("div");
      status.setAttribute("role", "status");
      const body = element("div");
      area.append(summary, names, status, body);
      panel.append(area);
      panel.hidden = false;
      let request: AbortController | undefined;
      const stop = () => {
        request?.abort();
        request = undefined;
        names.textContent = status.textContent = "";
        body.replaceChildren();
      };
      cleanups.push(() => { area.ontoggle = null; stop(); });
      area.ontoggle = () => {
        stop();
        if (!area.open || !valid() || !lookup.canPair(owner, "material")) return;
        lookup.clear();
        const locale = getLocale();
        const { signal } = request = new AbortController();
        const current = () => !signal.aborted && area.isConnected && area.open && !panel.hidden
          && locale === getLocale() && valid() && lookup.canPair(owner, "material");
        names.textContent = [...materials.values()].map(pick => label(pick, materials)).join(" + ");
        status.textContent = t("正在核对配方与每批用量…", "Checking recipes and quantities…");
        const targets = [...materials.values()].map(({ target, crop }) => ({ ...target, crop }));
        const href = (id: string) => selectionHref(owner, [owner], entryHash(id));
        void sharedRelations(targets, api, signal, href).then(({ rows }) => {
          if (!current()) return;
          if (!rows.length) {
            status.textContent = t("本库已收录的配方没有同时用到这组材料。", "No recorded recipe uses all these ingredients.");
            return;
          }
          status.textContent = t("选材仅用于查配方，库存和解锁情况请在游戏内核对。点成品另页查看。",
            "Check your inventory and unlocks in game. Open the product in a new tab.");
          const list = element("ul");
          list.append(...rows.map(row => result(row, current)));
          body.append(list);
        }).catch(() => {
          if (!current()) return;
          status.textContent = t("资料不全或版本不一致，暂时无法核实共同配方。", "Incomplete or mismatched data. Cannot verify shared recipes.");
          request?.abort();
        });
      };
    }
  }
  return { sync, clear };
}
