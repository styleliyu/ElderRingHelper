import type { ApiClient } from "./api/client";
import type { DatasetChoice, EntryDetailResponse } from "./api/types";
import { vanillaCraftingClient } from "./api/local-crafting";
import { MARKET_OWNER } from "./components/merchant-button";
import { renderCraftingGroup } from "./crafting-list-group";
import { CRAFTING_CHANGE, CRAFTING_PREFIX, readList, validGuideId, type CheckedRecipe, type CraftingList } from "./crafting-list-store";
import { datasetIds, datasetShortName } from "./dataset-selection";
import { element, statusElement } from "./dom";
import { checkedGuideRecipe } from "./entry-detail/guide-link-data";
import { loadVanillaRecipe } from "./entry-detail/vanilla-recipe";
import { datasetDisplayLabel, t } from "./i18n";
import { resolveRoute } from "./router";
import "./crafting-list.css";

async function loadRecipes(api: ApiClient, list: CraftingList, signal: AbortSignal, vanillaBuild?: string) {
  const recipes = new Map<string, CheckedRecipe>();
  const builds = new Set<string>();
  const { dataset, products } = list;
  let client: ApiClient;
  try {
    if (dataset === "eldenring") {
      const local = vanillaBuild && await vanillaCraftingClient(api, vanillaBuild, signal);
      if (!local) return { recipes, conflict: false, client: undefined };
      client = local;
    } else client = api.datasetId === dataset ? api : api.forDataset(dataset);
  } catch {
    return { recipes, conflict: false, client: undefined };
  }
  let next = 0;
  const worker = async () => {
    while (!signal.aborted && next < products.length) {
      const id = products[next++]!.entity_id;
      try {
        if (client.datasetId !== dataset) continue;
        if (dataset === "eldenring") {
          if (!vanillaBuild) continue;
          const recipe = await loadVanillaRecipe(client, id, vanillaBuild, signal);
          if (!recipe || signal.aborted || client.datasetId !== dataset || api.datasetId !== dataset
            || recipe.dataset !== dataset || recipe.entry.entity_id !== id || recipe.build_id !== vanillaBuild) continue;
          builds.add(recipe.build_id);
          recipes.set(id, recipe);
          continue;
        }
        const response = await client.entryDetail<EntryDetailResponse>(id, new URLSearchParams(), signal);
        if (signal.aborted || client.datasetId !== dataset || response?.entry?.entity_id !== id
          || response.schema_version !== "entry-detail-v1") continue;
        const recipe = checkedGuideRecipe(response, dataset);
        if (!recipe) continue;
        builds.add(recipe.build_id);
        recipes.set(id, recipe);
      } catch { /* Unavailable rows stay visible for retry or removal. */ }
    }
  };
  await Promise.all(Array.from({ length: Math.min(3, products.length) }, worker));
  if (builds.size > 1) recipes.clear();
  return { recipes, conflict: builds.size > 1, client };
}

export function mountCraftingList(
  host: HTMLElement, api: ApiClient, ids: string[], choices?: readonly DatasetChoice[],
  vanillaBuild?: string,
): () => void {
  host.classList.add("crafting-list-host");
  const selected = datasetIds(ids).filter(id => validGuideId(id) || (id === "eldenring" && !!vanillaBuild));
  const keys = new Set(selected.map(id => CRAFTING_PREFIX + id));
  const route = resolveRoute(location.hash).route;
  let jump = route.kind === "saved" && route.query.get("section") === "crafting";
  const panel = element("details", "crafting-list-panel");
  panel.open = jump || host.hasAttribute("data-restore");
  let controller: AbortController | undefined;
  const refresh = () => {
    controller?.abort();
    controller = new AbortController();
    const { signal } = controller;
    const lists = selected.map(readList).filter((list): list is CraftingList => Boolean(list?.products.length));
    const focused = host.contains(document.activeElement);
    host.replaceChildren();
    host.hidden = !lists.length;
    if (host.hidden) {
      if (focused) host.parentElement?.querySelector<HTMLElement>(".saved-backup__summary")?.focus();
      return;
    }
    const title = element("summary", "crafting-list__title", t("制作清单", "Crafting list"));
    host.append(panel);
    panel.replaceChildren(title, element("p", "crafting-list__hint", t(
      "仅保存在本机。各资料库分别合计材料，同一种库存只扣一次。",
      "Saved on this device. Ingredients are totaled per library before subtracting stock once.",
    )));
    if (focused) title.focus();
    for (const list of lists) {
      const group = element("section", "crafting-list");
      group.dataset.dataset = list.dataset;
      const choice = choices?.find(option => option.id === list.dataset);
      const label = choice ? datasetShortName(choice) : datasetDisplayLabel(list.dataset);
      const loading = statusElement("p", "crafting-list__hint", t("正在核对配方…", "Checking recipes…"));
      group.append(element("h3", "", label), loading);
      panel.append(group);
      void loadRecipes(api, list, signal, vanillaBuild).then(({ recipes, conflict, client }) => {
        if (signal.aborted) return;
        const idsForSale = choice?.mod_collection?.shop_ingredients;
        const shops = choice?.catalog_summary?.facets.guide_roles?.find(row => row.value === "shop_stock")?.count;
        const market = list.dataset === MARKET_OWNER && client?.datasetId === MARKET_OWNER
          && Array.isArray(idsForSale) && idsForSale.length && shops
          ? { selected: ids, signal, load: client.merchantStock.bind(client), count: shops, idsForSale: new Set(idsForSale) }
          : undefined;
        renderCraftingGroup(group, host, label, list, recipes, conflict, refresh, market);
      });
    }
    // The app appends the saved-page shell after mounting its children.
    if (jump) queueMicrotask(() => {
      if (signal.aborted || !title.isConnected) return;
      jump = false;
      if (history.state?.savedView?.key || !document.activeElement?.matches('body, a[href$="#/saved?section=crafting"]')) return;
      title.focus({ preventScroll: true });
      title.scrollIntoView?.({ block: "start" });
    });
  };
  const onStorage = (event: StorageEvent) => {
    if (event.key === null || keys.has(event.key)) refresh();
  };
  const onChange = (event: Event) => {
    const change = (event as CustomEvent).detail;
    if (change?.source !== host && selected.includes(change?.dataset)) refresh();
  };
  window.addEventListener("storage", onStorage);
  window.addEventListener(CRAFTING_CHANGE, onChange);
  refresh();
  return () => {
    controller?.abort();
    window.removeEventListener("storage", onStorage);
    window.removeEventListener(CRAFTING_CHANGE, onChange);
    host.replaceChildren();
    host.hidden = true;
  };
}
