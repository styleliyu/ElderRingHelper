import { describe, expect, it, onTestFinished, vi } from "vitest";
import { upgradeControl } from "./upgrade-control";

function setup(levels: readonly number[] = [0, 3, 5, 10], selected = 3) {
  const change = vi.fn();
  const control = upgradeControl(levels, selected, change);
  const { input, element } = control;
  document.body.append(element);
  onTestFinished(() => element.remove());
  const action = (label: string) => [...element.querySelectorAll("button")].find(b => b.textContent === label)!;
  const key = (key: string, isComposing = false) =>
    input.dispatchEvent(new KeyboardEvent("keydown", { key, isComposing, cancelable: true, bubbles: true }));
  const edit = (value: string) => {
    input.focus();
    input.value = value;
    input.dispatchEvent(new Event("input"));
  };
  return { input, element, change, control, action, key, edit };
}

describe("强化等级", () => {
  it("加减按合法档位跳转，首尾按钮不会重复提交", () => {
    const levels = Object.freeze([10, 3, 5, 0, 3, -1, 1.2, NaN]);
    const { input, control, action, change } = setup(levels);
    expect(input.getAttribute("aria-label")).toBe("强化等级");
    expect(input.inputMode).toBe("numeric");
    expect(input.getAttribute("aria-valuemax")).toBe("10");
    expect(input.value).toBe("3");
    expect(change).not.toHaveBeenCalled();
    const seen: string[] = [];
    change.mockImplementation(() => seen.push(control.value));
    for (const label of ["+", "−", "满级", "+", "归零", "−"]) action(label).click();
    expect(seen).toEqual(["5", "3", "10", "0"]);
    expect(input.value).toBe("0");
    expect(action("归零").disabled).toBe(true);
    expect(action("−").disabled).toBe(true);
  });

  it("手输只在回车、失焦或外部 change 时生效，各提交一次", () => {
    const { input, control, change, key, edit } = setup();
    edit("10");
    expect(control.value).toBe("3");
    expect(change).not.toHaveBeenCalled();
    expect(key("Enter", true)).toBe(true);
    expect(change).not.toHaveBeenCalled();
    expect(key("Enter")).toBe(false);
    expect(control.value).toBe("10");
    input.dispatchEvent(new Event("change"));
    input.blur();
    expect(change).toHaveBeenCalledTimes(1);
    edit("05");
    input.blur();
    expect(control.value).toBe("5");
    expect(input.value).toBe("5");
    input.value = "0";
    input.dispatchEvent(new Event("change", { bubbles: true }));
    expect(control.value).toBe("0");
    expect(change).toHaveBeenCalledTimes(3);
  });

  it("键盘选至边界时把焦点交给等级输入框，仍可用方向键调整", () => {
    const { input, action, key, change } = setup();
    action("满级").focus();
    action("满级").click();
    expect(document.activeElement).toBe(input);
    key("ArrowDown");
    expect(input.value).toBe("5");
    action("−").focus();
    action("−").click();
    expect(document.activeElement).toBe(action("−"));
    action("−").click();
    expect(document.activeElement).toBe(input);
    expect(input.value).toBe("0");
    expect(change).toHaveBeenCalledTimes(4);
  });

  it("撤回输入或提交非法档位都恢复上次合法值", () => {
    const { input, control, change, key, edit } = setup();
    edit("5");
    expect(key("Escape")).toBe(false);
    expect(input.value).toBe("3");
    for (const invalid of ["", " ", "1", "-1", "11", "3.1", "1e1", "0xA", "5级"]) {
      edit(invalid);
      key("Enter");
      expect(input.value).toBe("3");
    }
    input.blur();
    expect(control.value).toBe("3");
    expect(change).not.toHaveBeenCalled();
  });

  it("程序选档与请求回退同步按钮和输入框，不触发刷新", () => {
    const { input, control, change, action, edit } = setup();
    edit("5");
    control.value = "10";
    expect(action("+").disabled).toBe(true);
    expect(action("满级").disabled).toBe(true);
    expect(input.value).toBe("10");
    expect(input.getAttribute("aria-valuenow")).toBe("10");
    control.value = "7";
    expect(control.value).toBe("10");
    control.value = "0";
    input.blur();
    expect(input.value).toBe("0");
    expect(action("+").disabled).toBe(false);
    expect(change).not.toHaveBeenCalled();
  });

  it("在边界手输后直接点加减或满级，只提交最终档位", () => {
    const { input, control, change, action, edit } = setup(undefined, 0);
    const press = (label: string) => {
      const button = action(label);
      expect(button.disabled).toBe(false);
      const down = new Event("pointerdown", { bubbles: true, cancelable: true });
      if (button.dispatchEvent(down)) input.blur();
      button.click();
    };
    edit("5");
    press("−");
    expect(control.value).toBe("3");
    expect(change).toHaveBeenCalledTimes(1);
    edit("5");
    press("满级");
    expect(control.value).toBe("10");
    expect(change).toHaveBeenCalledTimes(2);
    edit("3");
    press("满级");
    expect(input.value).toBe("10");
    input.blur();
    expect(change).toHaveBeenCalledTimes(2);
  });

  it("方向键和首尾快捷键在稀疏档位内生效", () => {
    const { input, key, change, edit } = setup([2, 5, 10], 8);
    expect(input.value).toBe("2");
    input.focus();
    key("ArrowDown");
    expect(change).not.toHaveBeenCalled();
    key("ArrowUp");
    expect(input.value).toBe("5");
    key("End");
    expect(input.value).toBe("10");
    key("Home");
    expect(input.value).toBe("2");
    edit("5");
    key("ArrowRight");
    expect(input.value).toBe("10");
    key("ArrowLeft");
    expect(input.value).toBe("5");
    expect(change).toHaveBeenCalledTimes(5);
  });

  it("没有合法档位时不合成强化数值", () => {
    const { input, element, control, change } = setup([], 0);
    expect(input.disabled).toBe(true);
    expect(control.value).toBe("");
    expect(element.querySelector("button:enabled")).toBeNull();
    control.value = "10";
    expect(input.value).toBe("");
    expect(change).not.toHaveBeenCalled();
  });
});
