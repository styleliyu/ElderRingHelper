import { ApiClientError, type ApiClient } from "../api/client";
import type {
  AnsweringSettingsResponse,
  AnsweringSettingsUpdate,
  DiagnosticsResponse,
} from "../api/types";
import { createStatePanel } from "../components/state-panel";
import { t } from "../i18n";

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
    element("h2", undefined, t("问答模型", "Answering Model")),
    element("p", "muted", t("先支持 DeepSeek。保存后无需重启服务，返回问答页即可使用。", "DeepSeek is supported. Changes take effect immediately without restarting.")),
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
  consent.checked = true;
  consent.required = true;
  const consentLabel = element("label", "settings-consent");
  consentLabel.append(
    consent,
    element("span", undefined, t("允许把与问题相关的本地检索片段发送给 DeepSeek 生成回答。", "Allow sending relevant retrieved passages to DeepSeek to generate answers.")),
  );

  const feedback = element("p", "settings-feedback");
  feedback.setAttribute("role", "status");
  feedback.setAttribute("aria-live", "polite");
  const actions = element("div", "settings-actions");
  const save = element("button", "button button--primary", t("保存并启用", "Save & Enable"));
  save.type = "submit";
  const clear = element("button", "button button--quiet", t("清除本次网页配置", "Clear Session Key"));
  clear.type = "button";
  const test = element("button", "button button--secondary", t("测试连接", "Test Connection"));
  test.type = "button";
  const chat = element("a", "button button--secondary", t("返回问答", "Back to Q&A"));
  chat.href = "#/integrations";
  if (onReturnToChat) chat.addEventListener("click", (event) => {
    event.preventDefault();
    onReturnToChat();
  });
  actions.append(save, test, clear, chat);

  const updateView = (next: AnsweringSettingsResponse, message = ""): void => {
    state = next;
    activeStatus.textContent = state.configured
      ? `${t("已启用", "Enabled")}${state.active_model ? ` · ${state.active_model}` : ""}`
      : t("尚未配置", "Not Configured");
    activeStatus.dataset.available = String(state.configured);
    model.value = state.selected_model;
    clear.disabled = state.source !== "session";
    test.disabled = state.source !== "session";
    feedback.textContent = message || (
      state.session_status === "idle_expired" || state.session_status === "absolute_expired"
        ? t("本次问答会话已过期，请重新填写 DeepSeek 密钥。", "This answering session has expired; re-enter your DeepSeek key.")
        : state.source === "session"
        ? t("密钥只保存在当前本地服务的内存中；服务重启后需要重新填写。", "Key is stored only in local server memory and cleared on restart.")
        : state.source === "startup"
          ? t("当前使用服务启动配置。你可以在这里临时切换为 DeepSeek。", "Using startup configuration. You can temporarily override with DeepSeek here.")
          : t("填写密钥后即可启用问答。", "Enter your API key to enable Q&A.")
    );
  };

  form.append(
    field(t("服务商", "Provider"), provider, t("首期固定为 DeepSeek，服务地址不可由网页修改。", "Fixed to DeepSeek; endpoint cannot be modified from the browser.")),
    field(t("官方接口", "Endpoint"), endpoint),
    field(t("模型", "Model"), model),
    field(t("API 密钥", "API Key"), credential, t("不会写入浏览器存储、配置文件或接口响应。", "Never persisted to browser storage, config files, or API responses.")),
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
    feedback.textContent = t("正在启用 DeepSeek…", "Enabling DeepSeek…");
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
        updateView(response, t("DeepSeek 已启用，可以开始聊天或先测试连接。", "DeepSeek is enabled. Start chatting or test the connection."));
        onChange?.(response);
      },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        feedback.textContent = error instanceof ApiClientError
          ? error.message
          : t("保存失败，请确认本地服务仍在运行。", "Save failed; make sure the local service is running.");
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
    feedback.textContent = t("正在清除本次网页配置…", "Clearing session configuration…");
    const controller = new AbortController();
    controllers.add(controller);
    void api.clearAnsweringSettings(controller.signal).then(
      (response) => {
        if (controller.signal.aborted) return;
        updateView(response, t("本次网页配置已清除。", "Session configuration cleared."));
        onChange?.(response);
      },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        feedback.textContent = error instanceof ApiClientError
          ? error.message
          : t("清除失败，请稍后重试。", "Failed to clear; please try again.");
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
    feedback.textContent = t("正在测试 DeepSeek 连接…", "Testing DeepSeek connection…");
    const controller = new AbortController();
    controllers.add(controller);
    void api.testAnsweringSettings(controller.signal).then(
      (result) => { if (!controller.signal.aborted) feedback.textContent = result.message; },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        feedback.textContent = error instanceof ApiClientError
          ? error.message
          : t("连接测试失败，请稍后重试。", "Connection test failed; please try again.");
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
    t("设置对当前服务生效。", "Settings apply to the current local server instance."),
  ));
  target.replaceChildren(shell);
}

function renderRecovery(target: HTMLElement, state: AnsweringSettingsResponse): void {
  const recovery = element("div", "settings-recovery");
  recovery.append(createStatePanel({
    kind: "error",
    title: t("本地知识库尚未就绪", "Local Knowledge Base Not Ready"),
    message: t("当前 local-full 没有加载检索索引。请在项目根目录停止服务后，按下面的方式重新启动。", "No search index is loaded in local-full mode. Stop the server and restart from the project root:"),
  }));
  if (state.recovery_commands.length) {
    const command = element("pre", "integration-code");
    command.append(element("code", undefined, state.recovery_commands.join("\n")));
    recovery.append(command);
  }
  recovery.append(element(
    "p",
    "integration-safety",
    t("看到“资料库已就绪”后，再回到这里填写 DeepSeek 密钥。", "Return here to enter your DeepSeek key once the status reads Ready."),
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
    title: t("正在读取设置", "Loading Settings"),
    message: t("确认当前服务是否允许本机配置问答模型。", "Checking whether local model configuration is available."),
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
        title: t("当前模式不能修改问答设置", "Settings Restricted"),
        message: t("DeepSeek 设置只在本机 local-full 测试模式开放，公开演示不会接收密钥。", "DeepSeek settings are available only in local-full mode."),
        action: { label: t("返回检索", "Back to Search"), href: "#/search" },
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
        title: t("无法读取问答设置", "Failed to Load Settings"),
        message: error instanceof ApiClientError ? error.message : t("请确认本地服务仍在运行。", "Please make sure the local service is running."),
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
      title: t("无法读取服务状态", "Service Status Unavailable"),
      message: error instanceof ApiClientError ? error.message : t("请确认本地服务仍在运行。", "Please make sure the local service is running."),
    }));
  });

  return () => {
    disposed = true;
    for (const controller of controllers) controller.abort();
    controllers.clear();
  };
}
