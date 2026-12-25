import { ApiClientError, type ApiClient } from "../api/client";
import type { AnswerEvidence, AnswerResponse, AnsweringSettingsResponse, DiagnosticsResponse } from "../api/types";
import { createStatePanel } from "../components/state-panel";
import { isEn, t } from "../i18n";
import { DEFAULT_PREFERENCES, type BrowserPreferences } from "../settings/preferences";
import { bindCitationLinks, type CitationContext } from "./citations";

interface IntegrationsPageOptions {
  api: ApiClient;
  diagnostics?: Promise<DiagnosticsResponse>;
  openSettings?: () => void;
  preferences?: BrowserPreferences;
  subscribeSettings?: (listener: (state: AnsweringSettingsResponse) => void) => () => void;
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
  options: { pending?: boolean; response?: AnswerResponse; citations?: CitationContext } = {},
): HTMLElement {
  const row = element("article", `chat-message chat-message--${role}`);
  row.dataset.role = role;
  if (options.pending) row.dataset.pending = "true";
  const label = element("span", "chat-message__role", role === "user" ? t("你", "You") : t("交界地助手", "Elden RAG"));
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
      disclosure.append(element("summary", undefined, isEn() ? `View Sources (${evidence.length})` : `查看依据（${evidence.length}）`));
      const list = element("ol", "chat-evidence__list");
      const rows = evidence.map(item => {
        const entry = element("li");
        entry.append(element("strong", undefined, sourceLabel(item)));
        if (item.text) entry.append(element("p", undefined, item.text));
        list.append(entry);
        return { item, entry };
      });
      if (options.citations) bindCitationLinks(disclosure, rows, response, options.citations);
      disclosure.append(list);
      body.append(disclosure);
    }
  }
  thread.append(row);
  row.scrollIntoView?.({ block: "end", behavior: options.pending || document.documentElement.dataset.reducedMotion === "true" ? "auto" : "smooth" });
  return row;
}

function responseText(response: AnswerResponse): string {
  if (response.status === "ok" && response.answer?.trim()) return response.answer.trim();
  if (response.status === "no_evidence") {
    return t(
      "当前知识库里没有找到足够证据来回答这个问题。你可以换一个更具体的名称或地点再试。",
      "Not enough evidence was found in the knowledge base to answer this question. Try a more specific name or location.",
    );
  }
  if (response.status === "insufficient_evidence") {
    return t(
      "找到了相关资料，但证据还不足以形成可靠答案。你可以把问题问得更具体一些。",
      "Related passages were found, but evidence is insufficient for a reliable answer. Try asking more specifically.",
    );
  }
  if (response.status === "refused") return response.answer?.trim() || t("模型没有生成这次回答。", "The model declined to generate an answer.");
  if (response.error?.category === "provider_disabled") return t("回答模型尚未启用。请打开设置配置 DeepSeek。", "Answering model is not enabled. Configure DeepSeek in Settings.");
  if (response.error?.category === "provider_configuration") return t("DeepSeek 配置尚未就绪。请打开设置重新填写密钥。", "DeepSeek configuration is incomplete. Re-enter your API key in Settings.");
  if (response.error?.category === "provider_timeout") return t("第三方模型响应超时，请稍后重试。", "Model provider timed out; please try again later.");
  if (response.status === "retrieval_error") return t("知识库检索暂时不可用，请确认本地服务和索引状态。", "Knowledge base retrieval is temporarily unavailable; check local server status.");
  return t("这次回答没有成功生成，请稍后重试。", "Failed to generate an answer; please try again.");
}

function configurationGuide(openSettings: () => void): HTMLElement {
  const guide = element("section", "chat-setup");
  guide.append(element("h3", undefined, t("配置 DeepSeek 后开始问答", "Configure DeepSeek to Start Q&A")));
  guide.append(element(
    "p",
    "muted",
    t("打开侧边设置中的“API 与模型”，填写 DeepSeek 密钥后即可提问。", "Open \"API & Model\" in Settings and enter your DeepSeek key to ask questions."),
  ));
  const action = element("button", "button button--primary", t("打开设置", "Open Settings"));
  action.type = "button";
  action.addEventListener("click", openSettings);
  guide.append(action, element(
    "p",
    "integration-safety",
    t("密钥只保存在当前本地服务的内存中，服务重启后需要重新填写。", "Keys are stored only in local server memory and cleared on restart."),
  ));
  return guide;
}

function renderChat(
  target: HTMLElement,
  response: DiagnosticsResponse,
  api: ApiClient,
  controllers: Set<AbortController>,
  options: IntegrationsPageOptions,
): () => void {
  const diagnostics = answeringDiagnostics(response);
  const { datasetId } = api;
  let citations = new AbortController();
  let ready = diagnostics.status === "ready";
  const shell = element("div", ready ? "chat-page" : "chat-page chat-page--unconfigured");

  const heading = element("section", "chat-heading");
  const title = element("div");
  title.append(
    element("p", "eyebrow", t("证据优先问答", "EVIDENCE-FIRST CHAT")),
    element("h2", undefined, t("询问交界地", "Ask the Lands Between")),
    element("p", "muted", t("每个问题都会先检索本地知识库，再由已配置的模型依据证据组织回答。", "Every question searches the local knowledge base first, then synthesizes an evidence-backed answer.")),
  );
  const status = element("span", "integration-status", ready ? t("模型已就绪", "Model Ready") : t("等待 API 配置", "Awaiting API Setup"));
  status.dataset.available = String(ready);
  const headingActions = element("div", "chat-heading__actions");
  const settingsButton = element("button", "button button--secondary", t("问答设置", "Q&A Settings"));
  settingsButton.type = "button";
  settingsButton.setAttribute("aria-haspopup", "dialog");
  headingActions.append(status, settingsButton);
  heading.append(title, headingActions);

  const thread = element("div", "chat-thread");
  thread.setAttribute("role", "log");
  thread.setAttribute("aria-live", "polite");
  const welcome = ready
    ? t("你好。你可以问我武器、人物、地点、获取方式或机制问题，我会附上本地资料依据。", "Hello! Ask about weapons, characters, locations, acquisition, or mechanics with cited local evidence.")
    : t("聊天界面已经准备好。打开侧边设置中的“API 与模型”填写 DeepSeek 密钥后，即可在这里直接提问。", "Chat is ready. Open \"API & Models\" in Settings to configure DeepSeek and start asking questions.");
  appendMessage(thread, "assistant", welcome);

  const form = element("form", "chat-composer");
  const textarea = element("textarea", "chat-composer__input");
  textarea.name = "question";
  textarea.rows = 3;
  textarea.maxLength = 1000;
  textarea.placeholder = ready ? t("例如：暗月大剑在哪里获得？", "e.g. Where do I get the Dark Moon Greatsword?") : t("请先配置第三方 API", "Configure API key first");
  textarea.disabled = !ready;
  textarea.setAttribute("aria-label", t("输入问题", "Ask a question"));
  const actions = element("div", "chat-composer__actions");
  const shortcutHint = element("span", "chat-shortcut-hint");
  const updateShortcutHint = (): void => {
    shortcutHint.textContent = (options.preferences?.value ?? DEFAULT_PREFERENCES).sendShortcut === "enter"
      ? t("Enter 发送 · Shift + Enter 换行", "Enter to send · Shift + Enter for newline")
      : t("Ctrl / ⌘ + Enter 发送 · Enter 换行", "Ctrl / ⌘ + Enter to send · Enter for newline");
  };
  updateShortcutHint();
  const unsubscribePreferences = options.preferences?.subscribe(updateShortcutHint);
  const reset = element("button", "button button--secondary", t("清空对话", "Clear Chat"));
  reset.type = "button";
  const submit = element("button", "button", t("发送", "Send"));
  submit.type = "submit";
  submit.disabled = !ready;
  actions.append(shortcutHint, reset, submit);
  form.append(textarea, actions);

  let guide: HTMLElement | null = null;
  const openSettings = (): void => options.openSettings?.();

  const updateReady = (next: AnsweringSettingsResponse): void => {
    ready = next.configured;
    shell.classList.toggle("chat-page--unconfigured", !ready);
    status.textContent = ready ? t("模型已就绪", "Model Ready") : t("等待 API 配置", "Awaiting API Setup");
    status.dataset.available = String(ready);
    textarea.disabled = !ready || controllers.size > 0;
    submit.disabled = !ready || controllers.size > 0;
    textarea.placeholder = ready ? t("例如：暗月大剑在哪里获得？", "e.g. Where do I get the Dark Moon Greatsword?") : t("请先配置第三方 API", "Configure API key first");
    if (ready) {
      guide?.remove();
      guide = null;
      appendMessage(thread, "assistant", t("DeepSeek 已为当前会话启用，现在可以直接提问。", "DeepSeek is enabled for this session. Ask away!"));
    } else if (!guide) {
      guide = configurationGuide(openSettings);
      shell.insertBefore(guide, shell.lastElementChild);
    }
  };

  const unsubscribeSettings = options.subscribeSettings?.(updateReady);
  settingsButton.addEventListener("click", openSettings);

  reset.addEventListener("click", () => {
    citations.abort();
    citations = new AbortController();
    for (const controller of controllers) controller.abort();
    controllers.clear();
    thread.replaceChildren();
    appendMessage(thread, "assistant", welcome);
    textarea.value = "";
    textarea.disabled = !ready;
    submit.disabled = !ready;
    textarea.focus();
  });

  const submitQuestion = async (): Promise<void> => {
    const question = textarea.value.trim();
    if (!ready || !question || submit.disabled) return;
    textarea.value = "";
    textarea.disabled = true;
    submit.disabled = true;
    appendMessage(thread, "user", question);
    const pending = appendMessage(thread, "assistant", t("正在检索资料并组织回答…", "Searching evidence and drafting answer…"), { pending: true });
    const controller = new AbortController();
    controllers.add(controller);
    try {
      const answer = await api.answer({ query: question }, controller.signal);
      if (controller.signal.aborted || api.datasetId !== datasetId) return;
      pending.remove();
      appendMessage(thread, "assistant", responseText(answer), {
        response: answer,
        citations: { api, diagnostics: response, signal: citations.signal },
      });
    } catch (error) {
      pending.remove();
      if (!controller.signal.aborted) {
        appendMessage(
          thread,
          "assistant",
          error instanceof ApiClientError ? error.message : t("无法完成这次问答，请稍后重试。", "Could not complete this request; please try again."),
        );
      }
    } finally {
      if (controllers.delete(controller) && !controllers.size) {
        textarea.disabled = !ready;
        submit.disabled = !ready;
        if (ready) textarea.focus();
      }
    }
  };

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    void submitQuestion();
  });
  textarea.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || event.isComposing || event.keyCode === 229 || event.shiftKey || event.altKey) return;
    const shortcut = (options.preferences?.value ?? DEFAULT_PREFERENCES).sendShortcut;
    const send = shortcut === "ctrl-enter" ? event.ctrlKey || event.metaKey : !event.ctrlKey && !event.metaKey;
    if (send) {
      event.preventDefault();
      void submitQuestion();
    }
  });

  shell.append(heading, thread, form);
  if (!ready) {
    guide = configurationGuide(openSettings);
    shell.append(guide);
  }
  shell.append(element(
    "p",
    "chat-privacy",
    t("刷新页面会清空当前会话。", "Refreshing the page clears the current conversation."),
  ));
  target.replaceChildren(shell);
  return () => {
    citations.abort();
    unsubscribeSettings?.();
    unsubscribePreferences?.();
  };
}

export function mountIntegrationsPage(container: HTMLElement, options: IntegrationsPageOptions): () => void {
  let disposed = false;
  const diagnosticsController = new AbortController();
  const answerControllers = new Set<AbortController>();
  let disposeChat: (() => void) | null = null;
  const workspace = element("div", "integrations-page");
  workspace.setAttribute("aria-busy", "true");
  workspace.append(createStatePanel({
    kind: "loading",
    title: t("正在读取问答状态", "Loading Q&A Status"),
    message: t("确认知识库与回答模型是否就绪。", "Checking knowledge base and answering model status."),
  }));
  container.append(workspace);

  void (options.diagnostics ?? options.api.diagnostics(diagnosticsController.signal)).then(
    (response) => {
      if (disposed) return;
      workspace.setAttribute("aria-busy", "false");
      disposeChat = renderChat(workspace, response, options.api, answerControllers, options);
    },
    (error: unknown) => {
      if (disposed) return;
      workspace.setAttribute("aria-busy", "false");
      const message = error instanceof ApiClientError
        ? error.message
        : t("无法读取服务状态；请确认本地 API 已启动。", "Could not reach the service; make sure the local API is running.");
      workspace.replaceChildren(createStatePanel({ kind: "error", title: t("问答服务不可用", "Q&A Unavailable"), message }));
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
