import { expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import { loadVanillaRecipe } from "./vanilla-recipe";

it("reports a failed interactive read separately from a missing or cancelled recipe", async () => {
  const controller = new AbortController();
  const error = new Error("offline");
  const entryDetail = vi.fn().mockRejectedValue(error);
  const api = { datasetId: "eldenring", entryDetail } as unknown as ApiClient;
  const read = (throwOnError?: boolean) => loadVanillaRecipe(api, "er:goods:123", "build", controller.signal,
    throwOnError ? { throwOnError } : undefined);
  await expect(read()).resolves.toBeUndefined();
  await expect(read(true)).rejects.toBe(error);
  entryDetail.mockResolvedValueOnce({ status: "not_found" });
  await expect(read(true)).resolves.toBeUndefined();
  const pending = read(true);
  controller.abort();
  await expect(pending).resolves.toBeUndefined();
  expect(entryDetail).toHaveBeenCalledTimes(4);
});
