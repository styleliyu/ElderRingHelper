import type { ViewState } from "../components/state-panel";

export const viewStateFixtures: readonly ViewState[] = [
  {
    kind: "loading",
    title: "正在读取",
    message: "正在从当前只读 build 获取内容。",
  },
  {
    kind: "empty",
    title: "暂无可展示内容",
    message: "请求成功，但当前条件下没有结果。0 与空集合不会被当作缺失。",
  },
  {
    kind: "error",
    title: "请求未完成",
    message: "本地服务暂时不可用，请检查运行状态后重试。",
    action: { label: "查看接入方式", href: "#/integrations" },
  },
  {
    kind: "restricted",
    title: "当前数据范围受限",
    message: "此内容不属于当前 profile；页面不会回退读取本地专有数据。",
  },
] as const;
