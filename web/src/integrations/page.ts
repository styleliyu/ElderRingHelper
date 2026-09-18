import { ApiClientError, type ApiClient } from "../api/client";
import type { AnswerEvidence, AnswerResponse, AnsweringSettingsResponse, DiagnosticsResponse } from "../api/types";
import { createStatePanel } from "../components/state-panel";
import { mountSettingsPage } from "../settings/page";

interface IntegrationsPageOptions {
  api: ApiClient;
  openSettings?: boolean;
}

interface AnsweringDiagnostics {
  status?: "ready" | "disabled" | "unavailable" | string;
  provider_id?: string | null;
  model_id?: string | null;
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

function answeringDiagnostics(response: DiagnosticsResponse): AnsweringDiagnostics {
  const value = response.answering;
  return value && typeof value === "object" ? value as AnsweringDiagnostics : {};
}

function sourceLabel(evidence: AnswerEvidence): string {
  const source = evidence.source_refs[0];
  if (!source) return evidence.evidence_kind ?? evidence.evidence_type;
  const table = typeof source.table === "string" ? source.table : null;
  const type = typeof source.source_type === "string"
    ? source.source_type
    : typeof source.source_kind === "string"
      ? source.source_kind
      : null;
  return [evidence.evidence_kind ?? evidence.evidence_type, table ?? type]
    .filter((value): value is string => Boolean(value))
    .join(" · ");
}

function appendMessage(
  thread: HTMLElement,
  role: "assistant" | "user",
  text: string,
  options: { pending?: boolean; response?: AnswerResponse } = {},
): HTMLElement {
  const row = element("article", `chat-message chat-message--${role}`);
  row.dataset.role = role;
  if (options.pending) row.dataset.pending = "true";
  const label = element("span", "chat-message__role", role === "user" ? "你" : "Elden RAG");
  const body = element("div", "chat-message__body");
  body.append(element("p", undefined, text));
  row.append(label, body);

  const response = options.response;
  if (response) {
    if (response.model) {
      body.append(element(
        "p",
        "chat-message__meta",
        `${response.model.provider_id} · ${response.model.model_id}`,
      ));
    }
    const citedIds = new Set(response.claims.flatMap((claim) => claim.evidence_ids));
    const evidence = response.evidence.filter((item) => citedIds.has(item.evidence_id));
    if (evidence.length) {
      const disclosure = element("details", "chat-evidence");
      disclosure.append(element("summary", undefined, `查看依据（${evidence.length}）`));
      const list = element("ol", "chat-evidence__list");
      for (const item of evidence) {
        const entry = element("li");
        entry.append(element("strong", undefined, sourceLabel(item)));
        if (item.text) entry.append(element("p", undefined, item.text));
        list.append(entry);
      }
      disclosure.append(list);
      body.append(disclosure);
    }
  }
  thread.append(row);
  row.scrollIntoView?.({ block: "end", behavior: options.pending ? "auto" : "smooth" });
  return row;
}

function responseText(response: AnswerResponse): string {
  if (response.status === "ok" && response.answer?.trim()) return response.answer.trim();
  if (response.status === "no_evidence") return "当前知识库里没有找到足够证据来回答这个问题。你可以换一个更具体的名称或地点再试。";
  if (response.status === "insufficient_evidence") return "找到了相关资料，但证据还不足以形成可靠答案。你可以把问题问得更具体一些。";
  if (response.status === "refused") return response.answer?.trim() || "模型没有生成这次回答。";
  if (response.error?.category === "provider_disabled") return "回答模型尚未启用。请打开设置配置 DeepSeek。";
  if (response.error?.category === "provider_configuration") return "DeepSeek 配置尚未就绪。请打开设置重新填写密钥。";
  if (response.error?.category === "provider_timeout") return "第三方模型响应超时，请稍后重试。";
  if (response.status === "retrieval_error") return "知识库检索暂时不可用，请确认本地服务和索引状态。";
  return "这次回答没有成功生成，请稍后重试。";
}

function configurationGuide(openSettings: () => void): HTMLElement {
  const guide = element("section", "chat-setup");
  guide.append(element("h3", undefined, "配置 DeepSeek 后开始问答"));
  guide.append(element(
    "p",
    "muted",
    "在当前问答页打开设置，填写 DeepSeek 密钥后无需重启服务。",
  ));
  const action = element("button", "button button--primary", "打开设置");
  action.type = "button";
  action.addEventListener("click", openSettings);
  guide.append(action, element(
    "p",
    "integration-safety",
    "密钥只保存在当前本地服务的内存中，服务重启后需要重新填写。",
  ));
  return guide;
}

function renderChat(
  target: HTMLElement,
  response: DiagnosticsResponse,
  api: ApiClient,
  controllers: Set<AbortController>,
  initiallyOpenSettings: boolean,
): () => void {
  const diagnostics = answeringDiagnostics(response);
  let ready = diagnostics.status === "ready";
  const shell = element("div", "chat-page");

  const heading = element("section", "chat-heading");
  const title = element("div");
  title.append(
    element("p", "eyebrow", "EVIDENCE-FIRST CHAT"),
    element("h2", undefined, "询问交界地"),
    element("p", "muted", "每个问题都会先检索本地知识库，再由已配置的模型依据证据组织回答。"),
  );
  const status = element("span", "integration-status", ready ? "模型已就绪" : "等待 API 配置");
  status.dataset.available = String(ready);
  const headingActions = element("div", "chat-heading__actions");
  const settingsButton = element("button", "button button--secondary", "问答设置");
  settingsButton.type = "button";
  settingsButton.setAttribute("aria-haspopup", "dialog");
  headingActions.append(status, settingsButton);
  heading.append(title, headingActions);

  const thread = element("div", "chat-thread");
  thread.setAttribute("role", "log");
  thread.setAttribute("aria-live", "polite");
  const welcome = ready
    ? "你好。你可以问我武器、人物、地点、获取方式或机制问题，我会附上本地资料依据。"
    : "聊天界面已经准备好。前往设置页启用 DeepSeek 后，就可以在这里直接提问。";
  appendMessage(thread, "assistant", welcome);

  const form = element("form", "chat-composer");
  const textarea = element("textarea", "chat-composer__input");
  textarea.name = "question";
  textarea.rows = 3;
  textarea.maxLength = 1000;
  textarea.placeholder = ready ? "例如：暗月大剑在哪里获得？" : "请先配置第三方 API";
  textarea.disabled = !ready;
  textarea.setAttribute("aria-label", "输入问题");
  const actions = element("div", "chat-composer__actions");
  const reset = element("button", "button button--secondary", "清空对话");
  reset.type = "button";
  const submit = element("button", "button", "发送");
  submit.type = "submit";
  submit.disabled = !ready;
  actions.append(reset, submit);
  form.append(textarea, actions);

  let guide: HTMLElement | null = null;
  let drawer: HTMLElement | null = null;
  let disposeSettings: (() => void) | null = null;

  const updateReady = (next: AnsweringSettingsResponse): void => {
    ready = next.configured;
    status.textContent = ready ? "模型已就绪" : "等待 API 配置";
    status.dataset.available = String(ready);
    textarea.disabled = !ready;
    submit.disabled = !ready;
    textarea.placeholder = ready ? "例如：暗月大剑在哪里获得？" : "请先配置第三方 API";
    if (ready) {
      guide?.remove();
      guide = null;
      appendMessage(thread, "assistant", "DeepSeek 已为当前会话启用，现在可以直接提问。");
    } else if (!guide) {
      guide = configurationGuide(openDrawer);
      shell.insertBefore(guide, shell.lastElementChild);
    }
  };

  const closeDrawer = (): void => {
    if (!drawer) return;
    disposeSettings?.();
    disposeSettings = null;
    drawer.remove();
    drawer = null;
    settingsButton.setAttribute("aria-expanded", "false");
    settingsButton.focus();
  };

  function openDrawer(): void {
    if (drawer) return;
    const panel = element("aside", "settings-drawer");
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-modal", "true");
    panel.setAttribute("aria-labelledby", "answer-settings-title");
    const drawerHeader = element("div", "settings-drawer__header");
    const drawerTitle = element("h2", undefined, "问答设置");
    drawerTitle.id = "answer-settings-title";
    const close = element("button", "button button--quiet", "关闭设置");
    close.type = "button";
    close.addEventListener("click", closeDrawer);
    drawerHeader.append(drawerTitle, close);
    const content = element("div", "settings-drawer__content");
    panel.append(drawerHeader, content);
    panel.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        closeDrawer();
        return;
      }
      if (event.key !== "Tab") return;
      const focusable = [...panel.querySelectorAll<HTMLElement>(
        'button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
      )];
      const first = focusable[0];
      const last = focusable.at(-1);
      if (!first || !last) return;
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    });
    shell.append(panel);
    drawer = panel;
    settingsButton.setAttribute("aria-expanded", "true");
    disposeSettings = mountSettingsPage(content, { api, onChange: updateReady });
    close.focus();
  }

  settingsButton.addEventListener("click", openDrawer);

  reset.addEventListener("click", () => {
    for (const controller of controllers) controller.abort();
    controllers.clear();
    thread.replaceChildren();
    appendMessage(thread, "assistant", welcome);
    textarea.value = "";
    textarea.focus();
  });

  const submitQuestion = async (): Promise<void> => {
    const question = textarea.value.trim();
    if (!ready || !question || submit.disabled) return;
    textarea.value = "";
    textarea.disabled = true;
    submit.disabled = true;
    appendMessage(thread, "user", question);
    const pending = appendMessage(thread, "assistant", "正在检索资料并组织回答…", { pending: true });
    const controller = new AbortController();
    controllers.add(controller);
    try {
      const answer = await api.answer({ query: question }, controller.signal);
      pending.remove();
      appendMessage(thread, "assistant", responseText(answer), { response: answer });
    } catch (error) {
      pending.remove();
      if (!controller.signal.aborted) {
        appendMessage(
          thread,
          "assistant",
          error instanceof ApiClientError ? error.message : "无法完成这次问答，请稍后重试。",
        );
      }
    } finally {
      controllers.delete(controller);
      textarea.disabled = !ready;
      submit.disabled = !ready;
      if (ready) textarea.focus();
    }
  };

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    void submitQuestion();
  });
  textarea.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void submitQuestion();
    }
  });

  shell.append(heading, thread, form);
  if (!ready) {
    guide = configurationGuide(openDrawer);
    shell.append(guide);
  }
  shell.append(element(
    "p",
    "chat-privacy",
    "会话只保留在当前页面内存中；刷新页面即清空。每条问题独立检索，历史回答不会被当作新证据。",
  ));
  target.replaceChildren(shell);
  if (initiallyOpenSettings) openDrawer();
  return () => {
    disposeSettings?.();
    disposeSettings = null;
    drawer?.remove();
    drawer = null;
  };
}

export function mountIntegrationsPage(container: HTMLElement, options: IntegrationsPageOptions): () => void {
  let disposed = false;
  const diagnosticsController = new AbortController();
  const answerControllers = new Set<AbortController>();
  let disposeChat: (() => void) | null = null;
  const workspace = element("div", "integrations-page");
  workspace.setAttribute("aria-busy", "true");
  workspace.append(createStatePanel({ kind: "loading", title: "正在读取问答状态", message: "确认知识库与回答模型是否就绪。" }));
  container.append(workspace);

  void options.api.diagnostics(diagnosticsController.signal).then(
    (response) => {
      if (disposed) return;
      workspace.setAttribute("aria-busy", "false");
      disposeChat = renderChat(workspace, response, options.api, answerControllers, Boolean(options.openSettings));
    },
    (error: unknown) => {
      if (disposed) return;
      workspace.setAttribute("aria-busy", "false");
      const message = error instanceof ApiClientError
        ? error.message
        : "无法读取服务状态；请确认本地 API 已启动。";
      workspace.replaceChildren(createStatePanel({ kind: "error", title: "问答服务不可用", message }));
    },
  );

  return () => {
    disposed = true;
    disposeChat?.();
    diagnosticsController.abort();
    for (const controller of answerControllers) controller.abort();
    answerControllers.clear();
  };
}
