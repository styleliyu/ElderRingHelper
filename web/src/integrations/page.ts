import { ApiClientError, type ApiClient } from "../api/client";
import type { AnswerResponse, AnsweringSettingsResponse, DatasetChoice, DiagnosticsResponse } from "../api/types";
import { createStatePanel } from "../components/state-panel";
import { t } from "../i18n";
import { DEFAULT_PREFERENCES, type BrowserPreferences } from "../settings/preferences";
import { bindCitationLinks, type CitationContext } from "./citations";
import { sourceLabel, sourceText } from "./evidence";
import { localCatalog } from "./local-preview";
import { element, questionScope, scopeBanner } from "./workspace";
import "./chat.css";

interface IntegrationsPageOptions {
  api: ApiClient;
  activeChoice?: DatasetChoice;
  choices?: readonly DatasetChoice[];
  selected?: readonly string[];
  diagnostics?: Promise<DiagnosticsResponse>;
  openSettings?: () => void;
  preferences?: BrowserPreferences;
  subscribeSettings?: (listener: (state: AnsweringSettingsResponse) => void) => () => void;
}

interface AnsweringDiagnostics {
  status?: "ready" | "disabled" | "unavailable" | string;
}

function answeringDiagnostics(response: DiagnosticsResponse): AnsweringDiagnostics {
  const value = response.answering;
  return value && typeof value === "object" ? value as AnsweringDiagnostics : {};
}

function answerConfidence(response: AnswerResponse, sources: Set<string>): string {
  if (!response.claims.length || !sources.size) {
    return t("暂无可核对的引用，请谨慎参考。", "No sources to check. Treat this reply as unconfirmed.");
  }
  if (response.confidence === "uncertain" || response.claims.some(claim => claim.confidence === "uncertain")) {
    return t("结论尚不确定，请核对依据。", "This answer is uncertain. Check the sources below.");
  }
  if (response.confidence !== "supported" || response.claims.some(claim =>
    claim.confidence !== "supported" || !claim.evidence_ids.length || claim.evidence_ids.some(id => !sources.has(id)))) {
    return t("部分内容仍需核对。", "Some details need checking. See the sources below.");
  }
  return t("有资料支持。", "Supported by the sources below.");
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
  const label = element("span", "chat-message__role", role === "user" ? t("你", "You") : t("交界地助手", "Lands Between Guide"));
  const body = element("div", "chat-message__body");
  body.append(element("p", undefined, text));
  row.append(label, body);

  const response = options.response;
  if (response) {
    const citedIds = new Set(response.claims.flatMap((claim) => claim.evidence_ids));
    const evidence = response.evidence.filter((item) => citedIds.has(item.evidence_id));
    if (response.status === "ok" && response.answer?.trim()) {
      body.append(element("p", "chat-message__meta", answerConfidence(response, new Set(evidence.map(item => item.evidence_id)))));
    }
    if (evidence.length) {
      const disclosure = element("details", "chat-evidence");
      disclosure.append(element("summary", undefined, t("查看依据", "View Sources")));
      const list = element("ol", "chat-evidence__list");
      const rows = evidence.map(item => {
        const entry = element("li");
        entry.append(element("strong", undefined, sourceLabel(item)), element("p", undefined, sourceText(item)));
        list.append(entry);
        return { item, entry };
      });
      if (options.citations) bindCitationLinks(disclosure, rows, response, options.citations);
      disclosure.append(list);
      body.append(disclosure);
    }
  }
  thread.append(row);
  thread.scrollTop = row.offsetTop;
  return row;
}

function responseText(response: AnswerResponse): string {
  if (response.status === "ok" && response.answer?.trim()) return response.answer.trim();
  if (response.status === "no_evidence") {
    return t(
      "没有找到足够资料。请补充具体名称或地点再试。",
      "Not enough evidence was found in the knowledge base to answer this question. Try a more specific name or location.",
    );
  }
  if (response.status === "insufficient_evidence") {
    return t(
      "相关资料不足以确定答案。请补充细节再试。",
      "Related passages were found, but evidence is insufficient for a reliable answer. Try asking more specifically.",
    );
  }
  if (response.status === "refused") return t("暂时无法回答这个问题。试试具体物品或地点。", "I can’t answer this question. Try asking about a specific item or place.");
  if (response.status === "retrieval_error") return t("暂时查不到资料，请稍后重试或切换资料库。", "This library is temporarily unavailable. Try again later or switch libraries.");
  switch (response.error?.category) {
    case "provider_disabled":
      return t("问答尚未开启，请打开问答设置。", "Open Q&A Settings to turn on answers.");
    case "provider_configuration":
      return t("请在问答设置中检查密钥并测试连接。", "Check your key and test the connection in Q&A Settings.");
    case "provider_timeout":
      return t("回答超时，请重试或先查本地资料。", "The reply timed out. Try again later or look up local entries.");
    case "citation_missing":
    case "citation_unsupported":
    case "forged_citation":
    case "invalid_output":
      return t("无法核对这次回答，请换个问法或直接查阅词条。", "This reply could not be verified. Rephrase your question or check the entries directly.");
    default:
      return t("暂时无法回答，请重试或先查本地资料。", "No reply is available right now. Try later or look up local entries.");
  }
}

function configurationGuide(status: HTMLElement, openSettings: () => void, unavailable: boolean): HTMLElement {
  const guide = element("section", "chat-setup");
  const title = element("h2");
  title.append(status);
  const action = element("button", "button button--secondary", t("打开设置", "Open Settings"));
  action.type = "button";
  action.setAttribute("aria-haspopup", "dialog");
  action.setAttribute("aria-controls", "site-settings");
  action.addEventListener("click", openSettings);
  guide.append(title, element("p", "muted", unavailable
    ? t("请在设置中测试连接，或稍后重试。", "Check the connection in Q&A Settings or try again later.")
    : t("请在本机设置中填写密钥并授权。请勿将密钥粘贴到问题或搜索框。", "To ask the guide, enter your key and grant permission in Settings. Keep keys out of questions and searches."),
  ), action);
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
  const scope = questionScope(datasetId, options.activeChoice, options.selected);
  let citations = new AbortController();
  let ready = diagnostics.status === "ready";
  const shell = element("div", "chat-page");

  const heading = element("section", "chat-heading");
  const status = element("span", "integration-status");
  status.setAttribute("role", "status");
  const headingActions = element("div", "chat-heading__actions");
  const settingsButton = element("button", "button button--secondary", t("问答设置", "Q&A Settings"));
  settingsButton.type = "button";
  settingsButton.setAttribute("aria-haspopup", "dialog");
  settingsButton.setAttribute("aria-controls", "site-settings");
  headingActions.append(settingsButton);
  heading.append(scopeBanner(scope), headingActions);

  const thread = element("div", "chat-thread");
  thread.setAttribute("role", "log");
  thread.setAttribute("aria-live", "polite");
  thread.setAttribute("aria-label", t(`${scope.name} 问答记录`, `${scope.name} conversation`));
  thread.tabIndex = 0;
  const welcome = (): string => ready
    ? t("想了解哪件装备、哪位人物或哪个地点？", "Ask about weapons, characters or places. Expand the sources below a reply to read the evidence.")
    : t("可以直接查本地图鉴。", "Search the local catalog now, or turn on Q&A to ask a question.");
  appendMessage(thread, "assistant", welcome()).hidden = !ready;

  const form = element("form", "chat-composer");
  const textarea = element("textarea", "chat-composer__input");
  textarea.name = "question";
  textarea.rows = 3;
  textarea.required = true;
  textarea.maxLength = 1000;
  textarea.placeholder = t("例如，名刀月隐在哪里获得？", "For example, where do I get Moonveil?");
  textarea.setAttribute("aria-label", t("输入问题", "Ask a question"));
  textarea.setAttribute("aria-describedby", "chat-scope chat-privacy chat-shortcut");
  const catalog = localCatalog(scope, options, textarea, response);
  const actions = element("div", "chat-composer__actions");
  const shortcutHint = element("span", "chat-shortcut-hint");
  shortcutHint.id = "chat-shortcut";
  const updateShortcutHint = (): void => {
    const enter = (options.preferences?.value ?? DEFAULT_PREFERENCES).sendShortcut === "enter";
    textarea.setAttribute("aria-keyshortcuts", enter ? "Enter" : "Control+Enter Meta+Enter");
    shortcutHint.textContent = enter
      ? t("Enter 发送 · Shift + Enter 换行", "Enter to send · Shift + Enter for newline")
      : t("Ctrl / ⌘ + Enter 发送 · Enter 换行", "Ctrl / ⌘ + Enter to send · Enter for newline");
  };
  updateShortcutHint();
  const unsubscribePreferences = options.preferences?.subscribe(updateShortcutHint);
  const reset = element("button", "button button--secondary", t("清空对话", "Clear Chat"));
  reset.type = "button";
  reset.hidden = true;
  headingActions.append(reset);
  const submit = element("button", "button button--primary", t("发送", "Send"));
  submit.type = "submit";
  const updateSend = () => { submit.disabled = textarea.disabled || !textarea.value.trim(); };
  textarea.addEventListener("input", updateSend);
  submit.setAttribute("aria-describedby", "chat-scope");
  const privacy = element("p", "chat-privacy", t(
    "外部问答服务会收到你的问题和相关资料片段。刷新页面会清空对话。",
    "Sending shares your question and relevant excerpts with the external Q&A service. Refreshing clears this conversation.",
  ));
  privacy.id = "chat-privacy";
  actions.append(shortcutHint, submit);
  form.append(textarea, actions, privacy);
  const workbench = element("div", "chat-workbench");
  const conversation = element("div", "chat-conversation");
  conversation.append(thread, form);
  workbench.append(catalog.panel);
  shell.append(heading, workbench);

  let guide: HTMLElement | null = null;
  const openSettings = (): void => options.openSettings?.();

  const syncReady = (unavailable = false): void => {
    shell.classList.toggle("chat-page--unconfigured", !ready);
    status.textContent = ready ? t("可提问", "Ready to chat") : unavailable
      ? t("图鉴问答暂不可用", "Q&A unavailable") : t("图鉴问答未开启", "Q&A is off");
    status.dataset.available = String(ready);
    settingsButton.hidden = !ready;
    thread.hidden = !ready && reset.hidden;
    catalog.lookup.classList.toggle("button--primary", !ready);
    catalog.lookup.classList.toggle("button--secondary", ready);
    form.hidden = !ready;
    textarea.disabled = !ready || controllers.size > 0;
    updateSend();
    guide?.remove();
    if (ready) {
      headingActions.prepend(status);
      workbench.prepend(conversation);
    } else {
      guide = configurationGuide(status, openSettings, unavailable);
      conversation.append(guide);
      workbench.append(conversation);
    }
  };
  syncReady(diagnostics.status === "unavailable");
  const unsubscribeSettings = options.subscribeSettings?.(next => {
    if (ready === next.configured || api.datasetId !== datasetId) return;
    ready = next.configured;
    syncReady();
    appendMessage(thread, "assistant", ready
      ? t("已开启问答，现在可以提问。", "Q&A is on. Ask a question whenever you’re ready.")
      : t("问答已停用，仍可查本地图鉴。", "Q&A is off. Local catalog search is still available."));
  });
  settingsButton.addEventListener("click", openSettings);

  reset.addEventListener("click", () => {
    citations.abort();
    citations = new AbortController();
    for (const controller of controllers) controller.abort();
    controllers.clear();
    thread.replaceChildren();
    thread.hidden = !ready;
    appendMessage(thread, "assistant", welcome()).hidden = !ready;
    textarea.value = "";
    catalog.clear();
    reset.hidden = true;
    textarea.disabled = !ready;
    updateSend();
    if (ready) textarea.focus();
    else guide?.querySelector("button")?.focus();
  });

  const submitQuestion = async (): Promise<void> => {
    const draft = textarea.value;
    const question = draft.trim();
    if (!ready || !question || textarea.disabled || api.datasetId !== datasetId || citations.signal.aborted) return;
    const restoreDraft = () => {
      textarea.value = draft;
      catalog.remember(question);
    };
    textarea.value = "";
    catalog.remember(question);
    reset.hidden = false;
    textarea.disabled = true;
    submit.disabled = true;
    appendMessage(thread, "user", question);
    const pending = appendMessage(thread, "assistant", t("正在查阅资料…", "Searching evidence and drafting answer…"), { pending: true });
    const controller = new AbortController();
    controllers.add(controller);
    try {
      const answer = await api.answer({ query: question }, controller.signal);
      if (controller.signal.aborted || api.datasetId !== datasetId) return;
      if (answer.status === "retrieval_error" || answer.status === "provider_error" && answer.error?.retryable) {
        restoreDraft();
      }
      appendMessage(thread, "assistant", responseText(answer), {
        response: answer,
        citations: { api, diagnostics: response, scope, signal: citations.signal },
      });
    } catch (error) {
      if (!controller.signal.aborted && api.datasetId === datasetId) {
        restoreDraft();
        appendMessage(
          thread,
          "assistant",
          error instanceof ApiClientError ? error.message : t("暂时无法回答，请稍后重试。", "Could not answer this question. Please try again."),
        );
      }
    } finally {
      pending.remove();
      if (controllers.delete(controller) && !controllers.size) {
        textarea.disabled = !ready || api.datasetId !== datasetId;
        updateSend();
        if (!textarea.disabled && (document.activeElement === document.body || form.contains(document.activeElement))) {
          textarea.focus({ preventScroll: !textarea.value });
        }
      }
    }
  };

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    void submitQuestion();
  });
  textarea.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || event.repeat || event.isComposing || event.keyCode === 229 || event.shiftKey || event.altKey) return;
    const shortcut = (options.preferences?.value ?? DEFAULT_PREFERENCES).sendShortcut;
    const send = shortcut === "ctrl-enter" ? event.ctrlKey || event.metaKey : !event.ctrlKey && !event.metaKey;
    if (send) {
      event.preventDefault();
      void submitQuestion();
    }
  });

  target.replaceChildren(shell);
  return () => {
    catalog.dispose();
    citations.abort();
    unsubscribeSettings?.();
    unsubscribePreferences?.();
  };
}

export function mountIntegrationsPage(container: HTMLElement, options: IntegrationsPageOptions): () => void {
  let disposed = false;
  const { datasetId } = options.api;
  const diagnosticsController = new AbortController();
  const answerControllers = new Set<AbortController>();
  let disposeChat: (() => void) | null = null;
  const workspace = element("div", "integrations-page");
  workspace.setAttribute("aria-busy", "true");
  const loading = element("p", "muted", t("正在加载问答…", "Loading Q&A…"));
  loading.setAttribute("role", "status");
  workspace.append(loading);
  container.append(workspace);

  const showUnavailable = (message: string): void => {
    const scope = questionScope(options.api.datasetId, options.activeChoice, options.selected);
    const catalog = localCatalog(scope, options);
    disposeChat = catalog.dispose;
    workspace.replaceChildren(
      createStatePanel({ kind: "error", title: t("问答服务不可用", "Q&A Unavailable"), message }),
      catalog.panel,
    );
  };
  void (options.diagnostics ?? options.api.diagnostics(diagnosticsController.signal)).then(
    (response) => {
      if (disposed) return;
      workspace.setAttribute("aria-busy", "false");
      if (options.api.datasetId !== datasetId) {
        showUnavailable(t("资料库已切换，请重新打开问答。", "The active library changed. Reopen Q&A to continue."));
        return;
      }
      disposeChat = renderChat(workspace, response, options.api, answerControllers, options);
    },
    (error: unknown) => {
      if (disposed) return;
      workspace.setAttribute("aria-busy", "false");
      const message = error instanceof ApiClientError
        ? error.message
        : t("请确认助手正在运行，再刷新页面。", "Q&A is unreachable. Check that the helper is running and refresh the page.");
      showUnavailable(message);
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
