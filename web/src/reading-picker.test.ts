import { afterEach, expect, it, vi } from "vitest";
import { ApiClient, ApiClientError } from "./api/client";
import { readingPicker } from "./reading-picker";

afterEach(() => {
  document.body.replaceChildren();
  vi.restoreAllMocks();
});

function setup(source: "saved" | "multi") {
  const api = new ApiClient({ mode: "fixture" });
  const datasets = ["eldenring", "convergence"].map(id => ({ id, available: true, label: id }));
  const registry = vi.spyOn(api, "datasets").mockResolvedValue({ default: "eldenring", datasets });
  const articles = ["eldenring", "convergence", "convergence"].map((owner, i) => ({
    owner, id: "er:weapon:" + i, type: "weapon", name: "月隐",
  }));
  const read = vi.fn();
  const picker = readingPicker<typeof articles[number]>({
    api, source, visible: () => [...articles], current: () => true,
    label: item => [item.owner, item.name],
    book: (choices, item) => choices.find(book => book.id === item.owner),
    verify: async (_api, book, article) => ({
      dataset: book.id, id: article.id, edition: "test", build: "test", version: "test", query: "", stat: "",
    }),
    read,
  });
  const { root } = picker;
  document.body.append(root);
  root.open = true;
  picker.update();
  const select = (index: number, value: string) => {
    const field = root.querySelectorAll("select")[index]!;
    field.value = value;
    field.dispatchEvent(new Event("change"));
    return field;
  };
  const left = select(0, "1"), right = select(1, "2");
  const action = root.querySelector("button")!;
  action.focus();
  return { ...picker, articles, left, right, select, action, read, registry };
}

for (const source of ["saved", "multi"] as const) {
  it(source + " preserves two choices and the keyboard position on a transient failure", async () => {
    const { left, right, read, action, registry, root } = setup(source);
    expect(right.options[1]!.disabled).toBe(true);
    expect(left.options[2]!.disabled).toBe(true);
    expect(left.options[1]!.text).toBe("eldenring · 月隐 · 武器");
    expect(right.options[2]!.text).not.toBe(right.options[3]!.text);
    registry.mockRejectedValueOnce(new ApiClientError("offline", "http", 503));
    action.click();
    await vi.waitFor(() => expect(root.querySelector("[role=status]")!.textContent).toContain("重试"));
    expect([left.value, right.value]).toEqual(["1", "2"]);
    expect(document.activeElement).toBe(action);
    expect(action.disabled).toBe(false);
    action.click();
    await vi.waitFor(() => expect(read).toHaveBeenCalledOnce());
    expect(registry).toHaveBeenCalledTimes(2);
    expect(read.mock.calls[0]![0].map((x: { id: string }) => x.id)).toEqual(["er:weapon:0", "er:weapon:1"]);
    expect(root.querySelector("a")).toBeNull();
  });

  it.each(["change", "remove", "reset"])(
    source + " prevents a late response from opening the previous pair after %s", async reason => {
      const { select, right, articles, update, reset, read, registry, action } = setup(source);
      action.click();
      expect(action.disabled).toBe(true);
      if (reason === "change") select(1, "3");
      if (reason === "remove") {
        articles.splice(1, 1);
        update();
        expect(right.value).toBe("");
      }
      if (reason === "reset") reset();
      expect(registry.mock.calls[0]![0]!.aborted).toBe(true);
      await new Promise(resolve => setTimeout(resolve, 0));
      expect(read).not.toHaveBeenCalled();
      if (reason === "change") {
        action.click();
        await vi.waitFor(() => expect(read).toHaveBeenCalledOnce());
        expect(read.mock.calls[0]![0][1].id).toBe("er:weapon:2");
      }
    },
  );
}
