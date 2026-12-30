import { ApiClientError, type ApiClient } from "../api/client";
import type { AnswerResponse, AnsweringSettingsResponse, DatasetChoice, DiagnosticsResponse } from "../api/types";
import { createStatePanel } from "../components/state-panel";
import { button as makeButton, statusElement } from "../dom";
import { t } from "../i18n";
import { DEFAULT_PREFERENCES, type BrowserPreferences } from "../settings/preferences";
import { requiresAuthorization, sessionExpired } from "../settings/session";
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
  onSessionInvalidated?: () => void;
  preferences?: BrowserPreferences;
  subscribeSettings?: (listener: (state: AnsweringSettingsResponse) => void) => () => void;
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
      disclosure.addEventListener("toggle", () => {
        if (disclosure.open && disclosure.offsetTop + disclosure.offsetHeight > thread.scrollTop + thread.clientHeight) {
          thread.scrollTop = disclosure.offsetTop;
        }
      });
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
    return t("没有找到足够资料。请补充具体名称或地点再试。", "Not enough evidence. Try a specific name or place.");
  }
  if (response.status === "insufficient_evidence") {
    return t("相关资料不足，请补充细节再试。", "Related entries are inconclusive. Add more detail.");
  }
  if (response.status === "refused") return t("暂时无法回答这个问题。试试具体物品或地点。", "I can’t answer this question. Try asking about a specific item or place.");
  if (response.status === "retrieval_error") return t("暂时查不到资料，请稍后重试或切换资料库。", "Try again later or switch libraries.");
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
      return t("无法核对这次回答，请换个问法或查阅词条。", "Unverified reply. Rephrase or check the entries.");
    default:
      return t("暂时无法回答，请重试或先查本地资料。", "No reply is available right now. Try later or look up local entries.");
  }
}

function settingsAction(label: string, openSettings: () => void) {
  const action = makeButton(label, openSettings, "button button--secondary");
  action.setAttribute("aria-haspopup", "dialog");
  action.setAttribute("aria-controls", "site-settings");
  return action;
}

function configurationGuide(status: HTMLElement, openSettings: () => void, unavailable: boolean): HTMLElement {
  const guide = element("section", "chat-setup");
  const title = element("h2");
  title.append(status);
  const action = settingsAction(t("打开设置", "Open Settings"), openSettings);
  guide.append(title, element("p", "muted", unavailable
    ? t("请检查问答设置，或稍后重试。", "Check Q&A Settings or try again later.")
    : t("在设置中填写密钥并授权。请勿将密钥粘贴到问题或搜索框。", "Enter your key and grant access in Settings. Keep keys out of questions and searches."),
  ), action);
  return guide;
}

function renderChat(
  target: HTMLElement,
  response: DiagnosticsResponse,
  api: ApiClient,
  options: IntegrationsPageOptions,
): () => void {
  const diagnostics = response.answering;
  const { datasetId } = api;
  const scope = questionScope(datasetId, options.activeChoice, options.selected);
  let citations = new AbortController();
  let ready = diagnostics?.status === "ready" && !sessionExpired(diagnostics.session_status);
  let cancelQuestion: ((retry?: boolean) => void) | undefined;
  const shell = element("div", "chat-page");

  const heading = element("section", "chat-heading");
  const status = statusElement("span", "integration-status");
  const headingActions = element("div", "chat-heading__actions");
  const openSettings = (): void => options.openSettings?.();
  const settingsButton = settingsAction(t("问答设置", "Q&A Settings"), openSettings);
  headingActions.append(settingsButton);
  heading.append(scopeBanner(scope), headingActions);

  const thread = element("div", "chat-thread");
  thread.setAttribute("role", "log");
  thread.setAttribute("aria-live", "polite");
  thread.setAttribute("aria-label", t(`${scope.name} 问答记录`, `${scope.name} conversation`));
  thread.tabIndex = 0;
  const welcome = (): string => ready
    ? t("想了解哪件装备、哪位人物或哪个地点？", "Ask about weapons, characters or places.")
    : t("可以直接查本地图鉴。", "Search the local catalog anytime.");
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
    shortcutHint.replaceChildren(
      element("span", undefined, enter ? t("Enter 发送", "Enter to send") : t("Ctrl / ⌘ + Enter 发送", "Ctrl / ⌘ + Enter to send")),
      " ",
      element("span", undefined, enter ? t("Shift + Enter 换行", "Shift + Enter for newline") : t("Enter 换行", "Enter for newline")),
    );
  };
  updateShortcutHint();
  const unsubscribePreferences = options.preferences?.subscribe(updateShortcutHint);
  const reset = makeButton(t("清空对话", "Clear Chat"), undefined, "button button--secondary");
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

  const syncReady = (unavailable = false): void => {
    shell.classList.toggle("chat-page--unconfigured", !ready);
    status.textContent = ready ? t("可提问", "Ready to chat") : unavailable
      ? t("图鉴问答暂不可用", "Q&A unavailable") : t("图鉴问答未开启", "Q&A is off");
    status.dataset.available = String(ready);
    settingsButton.hidden = !ready;
    headingActions.hidden = !ready && reset.hidden;
    thread.hidden = !ready && !thread.querySelector("[data-role=user]");
    catalog.lookup.classList.toggle("button--primary", !ready);
    catalog.lookup.classList.toggle("button--secondary", ready);
    form.hidden = !ready;
    textarea.disabled = !ready || !!cancelQuestion;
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
  syncReady(diagnostics?.status === "unavailable");
  const unsubscribeSettings = options.subscribeSettings?.(next => {
    const changed = ready !== next.configured;
    if (api.datasetId !== datasetId || !changed && !cancelQuestion) return;
    ready = next.configured;
    cancelQuestion?.(true);
    syncReady();
    if (changed) appendMessage(thread, "assistant", ready
      ? t("已开启问答，现在可以提问。", "Q&A is on. Ask a question whenever you’re ready.")
      : t("问答已停用，仍可查本地图鉴。", "Q&A is off. Local catalog search is still available."));
  });

  reset.addEventListener("click", () => {
    citations.abort();
    citations = new AbortController();
    cancelQuestion?.();
    thread.replaceChildren();
    headingActions.hidden = thread.hidden = !ready;
    appendMessage(thread, "assistant", welcome()).hidden = !ready;
    textarea.value = "";
    catalog.clear();
    reset.hidden = true;
    textarea.disabled = !ready;
    updateSend();
    if (ready) textarea.focus();
    else guide?.querySelector("button")?.focus();
  });

  const requireSettings = () => {
    ready = false;
    options.onSessionInvalidated?.();
    syncReady();
    if (document.activeElement === document.body) guide?.querySelector("button")?.focus();
  };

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
    const asked = appendMessage(thread, "user", question);
    const pending = appendMessage(thread, "assistant", t("正在查阅资料…", "Checking sources…"), { pending: true });
    const controller = new AbortController();
    cancelQuestion = retry => {
      controller.abort();
      pending.remove();
      if (retry) {
        asked.remove();
        restoreDraft();
      }
      cancelQuestion = undefined;
    };
    try {
      const answer = await api.answer({ query: question }, controller.signal);
      if (controller.signal.aborted || api.datasetId !== datasetId) return;
      if (answer.status === "provider_error" && answer.error?.category === "provider_disabled") {
        restoreDraft();
        requireSettings();
      } else if (answer.status === "retrieval_error" || answer.status === "provider_error" && answer.error?.retryable) {
        restoreDraft();
      }
      appendMessage(thread, "assistant", responseText(answer), {
        response: answer,
        citations: { api, diagnostics: response, scope, signal: citations.signal },
      });
    } catch (error) {
      if (!controller.signal.aborted && api.datasetId === datasetId) {
        restoreDraft();
        if (error instanceof ApiClientError && requiresAuthorization(error.code)) requireSettings();
        appendMessage(
          thread,
          "assistant",
          error instanceof ApiClientError ? error.message : t("暂时无法回答，请稍后重试。", "Could not answer this question. Please try again."),
        );
      }
    } finally {
      pending.remove();
      if (!controller.signal.aborted) {
        cancelQuestion = undefined;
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
    cancelQuestion?.();
    catalog.dispose();
    citations.abort();
    unsubscribeSettings?.();
    unsubscribePreferences?.();
  };
}

export function mountIntegrationsPage(container: HTMLElement, options: IntegrationsPageOptions): () => void {
  const { datasetId } = options.api;
  const controller = new AbortController();
  let disposeChat: (() => void) | null = null;
  const workspace = element("div", "integrations-page");
  workspace.setAttribute("aria-busy", "true");
  const loading = statusElement("p", "muted", t("正在加载问答…", "Loading Q&A…"));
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
  void (options.diagnostics ?? options.api.diagnostics(controller.signal)).then(
    (response) => {
      if (controller.signal.aborted) return;
      workspace.setAttribute("aria-busy", "false");
      if (options.api.datasetId !== datasetId) {
        showUnavailable(t("资料库已切换，请重新打开问答。", "The active library changed. Reopen Q&A to continue."));
        return;
      }
      disposeChat = renderChat(workspace, response, options.api, options);
    },
    (error: unknown) => {
      if (controller.signal.aborted) return;
      workspace.setAttribute("aria-busy", "false");
      const message = error instanceof ApiClientError
        ? error.message
        : t("请确认助手正在运行，再刷新页面。", "Q&A is unreachable. Check that the helper is running and refresh the page.");
      showUnavailable(message);
    },
  );

  return () => {
    controller.abort();
    disposeChat?.();
  };
}
