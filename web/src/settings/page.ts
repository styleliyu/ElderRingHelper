import { ApiClientError, type ApiClient } from "../api/client";
import type {
  AnsweringSettingsResponse,
  AnsweringSettingsUpdate,
  DiagnosticsResponse,
} from "../api/types";
import { createStatePanel } from "../components/state-panel";

export interface SettingsPageOptions {
  api: ApiClient;
  onChange?: (state: AnsweringSettingsResponse) => void;
  onReturnToChat?: () => void;
}

function element<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  className?: string,
  text?: string,
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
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
  api: ApiClient,
  controllers: Set<AbortController>,
  onChange?: (state: AnsweringSettingsResponse) => void,
  onReturnToChat?: () => void,
): void {
  let state = initial;
  const shell = element("div", "settings-page");
  const summary = element("section", "settings-summary");
  const summaryText = element("div");
  summaryText.append(
    element("p", "eyebrow", "ANSWER PROVIDER"),
    element("h2", undefined, "问答模型"),
    element("p", "muted", "先支持 DeepSeek。保存后无需重启服务，返回问答页即可使用。"),
  );
  const activeStatus = element("span", "integration-status");
  summary.append(summaryText, activeStatus);

  const form = element("form", "settings-form");
  const provider = element("input");
  provider.value = state.display_name;
  provider.readOnly = true;
  provider.setAttribute("aria-readonly", "true");

  const endpoint = element("input");
  endpoint.value = state.base_url;
  endpoint.readOnly = true;
  endpoint.setAttribute("aria-readonly", "true");

  const model = element("select");
  model.name = "model";
  model.setAttribute("aria-label", "DeepSeek 模型");
  for (const value of state.models) {
    const option = element("option");
    option.value = value;
    option.textContent = value === "deepseek-flash" ? "DeepSeek Flash（默认）" : "DeepSeek V4 Pro";
    model.append(option);
  }

  const credential = element("input");
  credential.type = "password";
  credential.name = "credential";
  credential.required = true;
  credential.maxLength = 512;
  credential.autocomplete = "new-password";
  credential.placeholder = "粘贴 DeepSeek API 密钥";
  credential.setAttribute("aria-label", "DeepSeek API 密钥");

  const consent = element("input");
  consent.type = "checkbox";
  consent.checked = true;
  consent.required = true;
  const consentLabel = element("label", "settings-consent");
  consentLabel.append(
    consent,
    element("span", undefined, "允许把与问题相关的本地检索片段发送给 DeepSeek 生成回答。"),
  );

  const feedback = element("p", "settings-feedback");
  feedback.setAttribute("role", "status");
  feedback.setAttribute("aria-live", "polite");
  const actions = element("div", "settings-actions");
  const save = element("button", "button button--primary", "保存并启用");
  save.type = "submit";
  const clear = element("button", "button button--quiet", "清除本次网页配置");
  clear.type = "button";
  const test = element("button", "button button--secondary", "测试连接");
  test.type = "button";
  const chat = element("a", "button button--secondary", "返回问答");
  chat.href = "#/integrations";
  if (onReturnToChat) chat.addEventListener("click", (event) => {
    event.preventDefault();
    onReturnToChat();
  });
  actions.append(save, test, clear, chat);

  const updateView = (next: AnsweringSettingsResponse, message = ""): void => {
    state = next;
    activeStatus.textContent = state.configured
      ? `已启用${state.active_model ? ` · ${state.active_model}` : ""}`
      : "尚未配置";
    activeStatus.dataset.available = String(state.configured);
    model.value = state.selected_model;
    clear.disabled = state.source !== "session";
    test.disabled = state.source !== "session";
    feedback.textContent = message || (
      state.session_status === "idle_expired" || state.session_status === "absolute_expired"
        ? "本次问答会话已过期，请重新填写 DeepSeek 密钥。"
        : state.source === "session"
        ? "密钥只保存在当前本地服务的内存中；服务重启后需要重新填写。"
        : state.source === "startup"
          ? "当前使用服务启动配置。你可以在这里临时切换为 DeepSeek。"
          : "填写密钥后即可启用问答。"
    );
  };

  form.append(
    field("服务商", provider, "首期固定为 DeepSeek，服务地址不可由网页修改。"),
    field("官方接口", endpoint),
    field("模型", model),
    field("API 密钥", credential, "不会写入浏览器存储、配置文件或接口响应。"),
    consentLabel,
    feedback,
    actions,
  );

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const value = credential.value;
    if (!value || !consent.checked || save.disabled) return;
    credential.value = "";
    save.disabled = true;
    clear.disabled = true;
    feedback.textContent = "正在启用 DeepSeek…";
    const controller = new AbortController();
    controllers.add(controller);
    const selectedModel: AnsweringSettingsUpdate["model"] = model.value === "deepseek-v4-pro"
      ? "deepseek-v4-pro"
      : "deepseek-flash";
    void api.configureAnswering({
      provider: "deepseek",
      model: selectedModel,
      credential: value,
      allow_local_text: true,
    }, controller.signal).then(
      (response) => {
        if (controller.signal.aborted) return;
        updateView(response, "DeepSeek 已启用，可以开始聊天或先测试连接。");
        onChange?.(response);
      },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        feedback.textContent = error instanceof ApiClientError
          ? error.message
          : "保存失败，请确认本地服务仍在运行。";
      },
    ).finally(() => {
      controllers.delete(controller);
      if (controller.signal.aborted) return;
      save.disabled = false;
      clear.disabled = state.source !== "session";
      test.disabled = state.source !== "session";
    });
  });

  clear.addEventListener("click", () => {
    if (clear.disabled) return;
    save.disabled = true;
    clear.disabled = true;
    feedback.textContent = "正在清除本次网页配置…";
    const controller = new AbortController();
    controllers.add(controller);
    void api.clearAnsweringSettings(controller.signal).then(
      (response) => {
        if (controller.signal.aborted) return;
        updateView(response, "本次网页配置已清除。");
        onChange?.(response);
      },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        feedback.textContent = error instanceof ApiClientError
          ? error.message
          : "清除失败，请稍后重试。";
      },
    ).finally(() => {
      controllers.delete(controller);
      if (controller.signal.aborted) return;
      save.disabled = false;
      clear.disabled = state.source !== "session";
      test.disabled = state.source !== "session";
    });
  });

  test.addEventListener("click", () => {
    if (test.disabled) return;
    test.disabled = true;
    feedback.textContent = "正在测试 DeepSeek 连接…";
    const controller = new AbortController();
    controllers.add(controller);
    void api.testAnsweringSettings(controller.signal).then(
      (result) => { if (!controller.signal.aborted) feedback.textContent = result.message; },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        feedback.textContent = error instanceof ApiClientError
          ? error.message
          : "连接测试失败，请稍后重试。";
      },
    ).finally(() => {
      controllers.delete(controller);
      if (controller.signal.aborted) return;
      test.disabled = state.source !== "session";
    });
  });

  updateView(state);
  shell.append(summary, form, element(
    "p",
    "settings-privacy",
    "该设置仅对当前 local-full 本机服务进程有效。第三方回答仍会经过本地证据引用校验。",
  ));
  target.replaceChildren(shell);
}

function renderRecovery(target: HTMLElement, state: AnsweringSettingsResponse): void {
  const recovery = element("div", "settings-recovery");
  recovery.append(createStatePanel({
    kind: "error",
    title: "本地知识库尚未就绪",
    message: "当前 local-full 没有加载检索索引。请在项目根目录停止服务后，按下面的方式重新启动。",
  }));
  if (state.recovery_commands.length) {
    const command = element("pre", "integration-code");
    command.append(element("code", undefined, state.recovery_commands.join("\n")));
    recovery.append(command);
  }
  recovery.append(element(
    "p",
    "integration-safety",
    "看到“资料库已就绪”后，再回到这里填写 DeepSeek 密钥。",
  ));
  target.replaceChildren(recovery);
}

export function mountSettingsPage(container: HTMLElement, options: SettingsPageOptions): () => void {
  let disposed = false;
  const controllers = new Set<AbortController>();
  const loading = element("div", "settings-page");
  loading.setAttribute("aria-busy", "true");
  loading.append(createStatePanel({
    kind: "loading",
    title: "正在读取设置",
    message: "确认当前服务是否允许本机配置问答模型。",
  }));
  container.append(loading);

  const diagnosticsController = new AbortController();
  controllers.add(diagnosticsController);
  void options.api.diagnostics(diagnosticsController.signal).then(async (diagnostics: DiagnosticsResponse) => {
    controllers.delete(diagnosticsController);
    if (disposed) return;
    if (diagnostics.profile !== "local-full") {
      loading.setAttribute("aria-busy", "false");
      loading.replaceChildren(createStatePanel({
        kind: "restricted",
        title: "当前模式不能修改问答设置",
        message: "DeepSeek 设置只在本机 local-full 测试模式开放，公开演示不会接收密钥。",
        action: { label: "返回检索", href: "#/search" },
      }));
      return;
    }
    const settingsController = new AbortController();
    controllers.add(settingsController);
    try {
      const settings = await options.api.answeringSettings(settingsController.signal);
      if (disposed) return;
      loading.setAttribute("aria-busy", "false");
      if (
        diagnostics.status !== "ready"
        || diagnostics.retrieval.status !== "ready"
        || !settings.search_ready
      ) {
        renderRecovery(loading, settings);
      } else {
        renderSettings(loading, settings, options.api, controllers, options.onChange, options.onReturnToChat);
      }
    } catch (error) {
      if (disposed) return;
      loading.setAttribute("aria-busy", "false");
      loading.replaceChildren(createStatePanel({
        kind: "error",
        title: "无法读取问答设置",
        message: error instanceof ApiClientError ? error.message : "请确认本地服务仍在运行。",
      }));
    } finally {
      controllers.delete(settingsController);
    }
  }, (error: unknown) => {
    controllers.delete(diagnosticsController);
    if (disposed) return;
    loading.setAttribute("aria-busy", "false");
    loading.replaceChildren(createStatePanel({
      kind: "error",
      title: "无法读取服务状态",
      message: error instanceof ApiClientError ? error.message : "请确认本地服务仍在运行。",
    }));
  });

  return () => {
    disposed = true;
    for (const controller of controllers) controller.abort();
    controllers.clear();
  };
}
