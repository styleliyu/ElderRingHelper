import { datasetReferenceLabel } from "../dataset-selection";
import { element } from "../dom";
import { t } from "../i18n";
import { entryHash, selectionHref } from "../router";
import { cropLabel, cropLibrary, entryLink, groupedCrops, mountCropSections, showCropLinks, type CropLookup } from "./screenshot-results";
import { sharedRelations } from "./shared-relations";

export function mountScreenshotRecipes(host: HTMLElement, lookup: CropLookup) {
  return mountCropSections(host, "screenshot-review__recipes", lookup, (picks, add) => {
    const books = groupedCrops(picks, item => item.type === "material" && lookup.canPair(item.owner, item.type));
    for (const [owner, materials] of books) {
      if (materials.length < 3) continue;
      const api = cropLibrary(lookup, owner, "material");
      if (!api) continue;
      const selection = api.selectionSignal;
      add({
        title: datasetReferenceLabel(owner) + t(" · 查所选材料的共同配方", " · Recipes using all selected ingredients"),
        unavailable: t("当前版本无法核实共同配方。", "Cannot verify recipes for this edition."),
        allowed: () => !selection.aborted && api.datasetId === owner && lookup.canPair(owner, "material"),
        async read(status, body, signal, current) {
          status.textContent = t("正在核对配方与每批用量…", "Checking recipes and quantities…");
          const targets = materials.map(({ target, crop }) => ({ ...target, crop }));
          const href = (id: string) => selectionHref(owner, [owner], entryHash(id));
          const { rows } = await sharedRelations(targets, api, signal, href);
          if (!current()) return;
          if (!rows.length) {
            const names = materials.map(pick => cropLabel(pick, materials)).join(" + ");
            status.textContent = t(`本库已收录的配方没有同时用到 ${names}。`, `No recorded recipe uses ${names} together.`);
            return;
          }
          const list = element("ul");
          for (const { href, label, note } of rows) {
            const row = element("li");
            row.append(entryLink(href, label, current), element("div", "", note));
            list.append(row);
          }
          showCropLinks(status, body, list);
        },
      });
    }
  });
}
