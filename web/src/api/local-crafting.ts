import type { ApiClient } from "./client";
import type { DatasetChoice } from "./types";

// The local registry also uses excerpt for the original game's reviewed subset.
export function originalGameSource(book: DatasetChoice) {
  if (book.id !== "eldenring" || book.api_prefix !== "" || !book.available
      || book.capabilities?.detail !== true || book.capabilities.catalog_names_only) return false;
  const release = book.release;
  if (release && (release.game !== "eldenring" || release.dataset !== book.id || !release.release?.trim())) return false;
  return !book.scope || book.scope === "snapshot"
    || (book.scope === "excerpt" && !!release && !book.mod_collection && book.capabilities.entry_links === true);
}

export async function checkCraftingLibrary(
  api: ApiClient, target: { owner: string; build: string }, signal: AbortSignal,
) {
  const { owner, build } = target;
  if (signal.aborted || api.datasetId !== owner || !build.trim()) throw new Error();
  const [registry, state] = await Promise.all([api.datasets(signal), api.diagnostics(signal)]);
  const books = registry.datasets.filter(book => book.id === owner);
  const book = books[0], caps = book?.capabilities;
  if (signal.aborted || api.datasetId !== owner || registry.default !== "eldenring" || books.length !== 1
    || !book?.available || book.api_prefix !== (owner === "eldenring" ? "" : "/datasets/" + owner)
    || (owner === "eldenring" && !originalGameSource(book))
    || caps?.entry_links !== true || caps.detail !== true || caps.catalog_names_only === true
    || state.status !== "ready" || state.profile !== "local-full" || state.capabilities?.detail !== true
    || state.detail?.status !== "ready" || state.detail.build_id !== build || state.detail.crafting_ready !== true
    || ![state.detail.recipes, state.detail.recipe_ingredients].every(count =>
      typeof count === "number" && Number.isSafeInteger(count) && count > 0)) throw new Error();
}

export async function vanillaCraftingClient(
  api: Partial<Pick<ApiClient, "datasetId" | "localReader">>, build: string, signal: AbortSignal,
) {
  if (api.datasetId !== "eldenring" || signal.aborted) return;
  const client = api.localReader?.();
  if (!client) return;
  await checkCraftingLibrary(client, { owner: "eldenring", build }, signal);
  if (!signal.aborted && api.datasetId === "eldenring") return client;
}
