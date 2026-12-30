import { ApiClientError, type ApiClient } from "../api/client";
import type {
  AnsweringSettingsResponse,
  AnsweringSettingsUpdate,
} from "../api/types";
import { createStatePanel } from "../components/state-panel";
import { button as makeButton, element, statusElement, textLink } from "../dom";
import { t } from "../i18n";
import { requiresAuthorization, sessionExpired } from "./session";

export interface SettingsPageOptions {
  api: ApiClient;
  onChange?: (state: AnsweringSettingsResponse) => void;
  onReturnToChat?: () => void;
}

function field(labelText: string, control: HTMLElement, hint?: string): HTMLLabelElement {
  const label = element("label", "settings-field");
  label.append(element("span", "settings-field__label", labelText), control);
  if (hint) label.append(element("span", "settings-field__hint", hint));
  return label;
}

function renderSettings(
  target: HTMLElement,
  initial: AnsweringSettingsResponse,
  { api, onChange, onReturnToChat }: SettingsPageOptions,
  signal: AbortSignal,
): void {
  let state = initial;
  const summary = element("div", "settings-summary");
  const provider = element("div");
  provider.append(
    element("h3", undefined, state.display_name),
    element("span", "settings-field__hint", state.base_url),
  );
  const activeStatus = element("span", "integration-status");
  summary.append(provider, activeStatus);

  const form = element("form", "settings-form");
  const model = element("select");
  model.name = "model";
  model.setAttribute("aria-label", t("DeepSeek 模型", "DeepSeek model"));
  for (const value of state.models) {
    const option = element("option");
    option.value = value;
    option.textContent = value === "deepseek-flash" ? t("DeepSeek Flash（默认）", "DeepSeek Flash (Default)") : "DeepSeek V4 Pro";
    model.append(option);
  }

  const credential = element("input");
  credential.type = "password";
  credential.name = "credential";
  credential.required = true;
  credential.maxLength = 512;
  credential.autocomplete = "new-password";
  credential.placeholder = t("粘贴 DeepSeek API 密钥", "Paste DeepSeek API key");
  credential.setAttribute("aria-label", t("DeepSeek API 密钥", "DeepSeek API key"));

  const consent = element("input");
  consent.type = "checkbox";
  consent.autocomplete = "off";
  consent.required = true;
  const consentLabel = element("label", "settings-consent");
  consentLabel.append(
    consent,
    element("span", undefined, t("允许将问题及相关本地资料片段发给 DeepSeek 生成回答。", "Allow DeepSeek to receive your question and relevant local excerpts to answer it.")),
  );

  const feedback = statusElement("p", "settings-feedback");
  feedback.setAttribute("aria-live", "polite");
  const actions = element("div", "settings-actions");
  const save = element("button", "button button--primary", t("保存并启用", "Save & Enable"));
  save.type = "submit";
  const clear = makeButton(t("清除本次密钥", "Clear Session Key"));
  const test = makeButton(t("测试连接", "Test Connection"), undefined, "button button--secondary");
  const chat = textLink("#/integrations", t("返回问答", "Back to Q&A"), "button button--secondary");
  if (onReturnToChat) chat.addEventListener("click", (event) => {
    event.preventDefault();
    onReturnToChat();
  });
  actions.append(save, test, clear, chat);

  let returnFocus: HTMLElement | undefined;
  const setBusy = (busy: boolean): void => {
    const active = document.activeElement;
    if (busy && active instanceof HTMLElement && form.contains(active)) returnFocus = active;
    save.disabled = model.disabled = credential.disabled = consent.disabled = busy;
    test.disabled = clear.disabled = busy || state.source !== "session";
    if (!busy && returnFocus) {
      if (active === document.body) (returnFocus.hidden ? credential : returnFocus).focus();
      returnFocus = undefined;
    }
  };

  const updateView = (message = ""): void => {
    activeStatus.textContent = state.source === "startup"
      ? t("使用默认服务", "Using default service")
      : state.configured ? t("已启用", "Enabled") : t("未填写密钥", "No key");
    activeStatus.dataset.available = String(state.configured);
    model.value = state.selected_model;
    consent.checked = state.source === "session" && state.session_status === "active";
    test.hidden = clear.hidden = state.source !== "session";
    feedback.textContent = message || (
      sessionExpired(state.session_status)
        ? t("问答授权已过期，请重新填写 DeepSeek 密钥。", "This answering session has expired; re-enter your DeepSeek key.")
        : state.source === "startup"
          ? t("保存后将临时改用 DeepSeek。", "Saving overrides the startup provider with DeepSeek for this session.")
          : ""
    );
  };
  const changed = (next: AnsweringSettingsResponse, message: string) => {
    state = next;
    updateView(message);
    onChange?.(next);
  };

  form.append(
    field(t("模型", "Model"), model),
    field(t("API 密钥", "API Key"), credential, t("密钥仅暂存于本机内存，重启助手或授权过期后需重新填写。", "The key stays in local server memory. Enter it again after restart.")),
    consentLabel,
    feedback,
    actions,
  );

  async function run<T>(message: string, submit: () => Promise<T>, success: (result: T) => void) {
    if (save.disabled || signal.aborted) return;
    setBusy(true);
    feedback.textContent = message;
    try {
      const result = await submit();
      if (!signal.aborted) success(result);
    } catch (error) {
      if (signal.aborted) return;
      if (error instanceof ApiClientError && requiresAuthorization(error.code)) {
        changed({ ...state, configured: false, source: "none", active_model: null, active_provider: null, session_status: "missing" }, error.message);
        return;
      }
      feedback.textContent = error instanceof ApiClientError
        ? error.message : t("操作失败，请检查本机助手后重试。", "Check the local service and try again.");
    } finally {
      if (!signal.aborted) setBusy(false);
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const value = credential.value;
    if (!value || !consent.checked || save.disabled) return;
    if (value !== value.trim()) {
      feedback.textContent = t("密钥首尾不能有空格。", "Remove spaces around the key.");
      credential.focus();
      return;
    }
    credential.value = "";
    const selectedModel: AnsweringSettingsUpdate["model"] = model.value === "deepseek-v4-pro"
      ? "deepseek-v4-pro" : "deepseek-flash";
    void run(t("正在启用 DeepSeek…", "Enabling DeepSeek…"),
      () => api.configureAnswering({
        provider: "deepseek", model: selectedModel, credential: value, allow_local_text: true,
      }, signal),
      response => changed(response, t("DeepSeek 已启用。", "DeepSeek is enabled.")),
    );
  });

  clear.addEventListener("click", () => {
    if (clear.disabled) return;
    credential.value = "";
    void run(t("正在清除本次密钥…", "Clearing session key…"),
      () => api.clearAnsweringSettings(signal),
      response => changed(response, t("本次密钥已清除。", "Session key cleared.")),
    );
  });

  test.addEventListener("click", () => {
    if (test.disabled) return;
    void run(t("正在测试连接…", "Testing connection…"),
      () => api.testAnsweringSettings(signal),
      result => {
        feedback.textContent = result.status === "reachable"
          ? t("DeepSeek 连接测试通过。", "DeepSeek is reachable.")
          : t("无法连接 DeepSeek，请检查密钥和网络，或稍后重试。", "Check your key and network, then try again.");
      },
    );
  });

  updateView();
  setBusy(false);
  target.replaceChildren(summary, form);
}

function renderRecovery(target: HTMLElement, state: AnsweringSettingsResponse): void {
  const recovery = element("div", "settings-recovery");
  recovery.append(createStatePanel({
    kind: "error",
    title: t("本机资料库尚未就绪", "Local Knowledge Base Not Ready"),
    message: t("请重启本机助手，待资料库就绪后再填写密钥。", "Restart the local service and wait for the library to be ready before entering your key."),
  }));
  if (state.recovery_commands.length) {
    const command = element("pre", "integration-code");
    command.append(element("code", undefined, state.recovery_commands.join("\n")));
    const instructions = element("details");
    instructions.append(
      element("summary", undefined, t("查看重启步骤", "Restart instructions")),
      element("p", "muted", t("关闭助手后，在项目目录运行以下命令。", "Stop the helper, then run these commands from the project folder.")),
      command,
    );
    recovery.append(instructions);
  }
  target.replaceChildren(recovery);
}

export function mountSettingsPage(container: HTMLElement, options: SettingsPageOptions): () => void {
  const controller = new AbortController();
  const { signal } = controller;
  const loading = element("div", "settings-page");
  const status = statusElement("p", "muted", t("正在读取设置…", "Loading settings…"));
  container.append(loading);

  async function load() {
    loading.setAttribute("aria-busy", "true");
    loading.replaceChildren(status);
    let title = t("无法连接本机助手", "Service Status Unavailable");
    try {
      const diagnostics = await options.api.diagnostics(signal);
      if (signal.aborted) return;
      if (diagnostics.profile !== "local-full" || diagnostics.answering?.ui_enabled === false) {
        loading.replaceChildren(createStatePanel({
          kind: "restricted",
          title: t("请在本机助手中修改问答设置", "Settings Restricted"),
          message: t("当前页面不接收密钥。", "This page does not accept keys."),
          action: { label: t("返回检索", "Back to Search"), href: "#/search" },
        }));
        return;
      }
      title = t("无法读取问答设置", "Failed to Load Settings");
      const settings = await options.api.answeringSettings(signal);
      if (signal.aborted) return;
      if (diagnostics.status !== "ready" || diagnostics.retrieval.status !== "ready" || !settings.search_ready) {
        renderRecovery(loading, settings);
      } else {
        renderSettings(loading, settings, options, signal);
      }
    } catch (error) {
      if (signal.aborted) return;
      loading.replaceChildren(createStatePanel({
        kind: "error", title,
        message: error instanceof ApiClientError ? error.message : t("请确认本机助手正在运行。", "Please make sure the local service is running."),
      }), makeButton(t("重试", "Retry"), load, "button button--secondary"));
    } finally {
      if (!signal.aborted) loading.setAttribute("aria-busy", "false");
    }
  }
  void load();
  return () => controller.abort();
}
