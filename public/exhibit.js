/** 手机扫码讲解页面：已审核内容、问答、证据与匿名反馈。 */

const pathParts = window.location.pathname.split("/").filter(Boolean);
const orgSlug = decodeURIComponent(pathParts[1] || "");
const exhibitSlug = decodeURIComponent(pathParts[2] || "");
const cacheKey = `railway-exhibit:${orgSlug}:${exhibitSlug}`;

let exhibit = null;
let currentMode = "public";
let currentAnswerId = null;
let offlineMode = !navigator.onLine;

const $ = (selector) => document.querySelector(selector);
const elements = {
  title: $("#exhibit-title"), path: $("#exhibit-path"), org: $("#organization-name"),
  version: $("#content-version"), modeContent: $("#mode-content"), modeSwitcher: $("#mode-switcher"),
  suggested: $("#suggested-questions"), question: $("#question-input"), ask: $("#ask-button"),
  answerRegion: $("#answer-region"), answerScope: $("#answer-scope"), answerText: $("#answer-text"),
  answerMessage: $("#answer-message"), answerRetry: $("#answer-retry"), evidence: $("#evidence-list"),
  offline: $("#offline-banner"), loadError: $("#load-error"), loadErrorText: $("#load-error-text"),
  retry: $("#retry-button"), feedback: $("#feedback-form"), feedbackStatus: $("#feedback-status"),
};

function textNode(tag, text, className = "") {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.textContent = text;
  return node;
}

function setOfflineMode(offline) {
  offlineMode = Boolean(offline || !navigator.onLine);
  elements.offline.hidden = !offlineMode;
  elements.question.disabled = offlineMode;
  elements.ask.disabled = offlineMode || !exhibit;
  elements.suggested.querySelectorAll("button").forEach((button) => {
    button.disabled = offlineMode;
  });
  elements.feedback.querySelectorAll("input, textarea, button").forEach((control) => {
    control.disabled = offlineMode;
  });
  if (exhibit) {
    elements.version.textContent = OfflineCache.exhibitVersionLabel(exhibit, offlineMode);
  }
}

function showLoadError(message) {
  exhibit = null;
  currentAnswerId = null;
  offlineMode = false;
  elements.title.textContent = "展项内容不可用";
  elements.path.textContent = "展项讲解";
  elements.org.textContent = "";
  elements.version.textContent = "内容已撤回或未发布";
  elements.modeSwitcher.replaceChildren();
  elements.modeContent.replaceChildren();
  elements.suggested.replaceChildren();
  elements.answerRegion.hidden = true;
  elements.answerText.replaceChildren();
  elements.evidence.replaceChildren();
  elements.feedback.hidden = true;
  elements.feedback.reset();
  elements.offline.hidden = true;
  elements.loadError.hidden = false;
  elements.loadErrorText.textContent = message;
  elements.question.disabled = true;
  elements.ask.disabled = true;
}

function renderExhibit(data, { offline = false } = {}) {
  exhibit = data;
  offlineMode = Boolean(offline || !navigator.onLine);
  elements.title.textContent = data.exhibit.title;
  elements.path.textContent = `${data.exhibit.exhibition_title} · ${data.exhibit.zone_title}`;
  elements.org.textContent = data.organization.name;
  elements.version.textContent = OfflineCache.exhibitVersionLabel(data, offlineMode);
  elements.loadError.hidden = true;
  elements.modeSwitcher.replaceChildren();
  const labels = { public: "大众速览", student: "学生学习", advanced: "深入学习", teacher: "教师版" };
  for (const mode of ["public", "student", "advanced", "teacher"]) {
    const button = textNode("button", labels[mode]);
    button.type = "button";
    button.dataset.mode = mode;
    button.disabled = !data.modes[mode]?.body?.trim();
    button.addEventListener("click", () => selectMode(mode));
    elements.modeSwitcher.append(button);
  }
  selectMode(data.modes[currentMode]?.body ? currentMode : "public");
  setOfflineMode(offlineMode);
}

function selectMode(mode) {
  if (!exhibit?.modes?.[mode]?.body) return;
  currentMode = mode;
  document.querySelectorAll("#mode-switcher button").forEach((button) => {
    button.classList.toggle("active", button.dataset.mode === mode);
  });
  const content = exhibit.modes[mode];
  elements.modeContent.replaceChildren(
    textNode("h2", content.title || exhibit.exhibit.title),
    textNode("p", content.body),
  );
  elements.suggested.replaceChildren();
  for (const question of content.suggested_questions || []) {
    const button = textNode("button", question);
    button.type = "button";
    button.addEventListener("click", () => {
      elements.question.value = question;
      askQuestion();
    });
    elements.suggested.append(button);
  }
  elements.question.placeholder = content.suggested_questions?.[0] || "输入关于这个展项的问题";
  setOfflineMode(offlineMode);
}

function sourceText(source) {
  return source.publisher ? `${source.title} · ${source.publisher}` : source.title;
}

function appendSources(container, sources) {
  for (const source of sources || []) {
    const line = textNode("div", "");
    let target = null;
    try {
      const parsed = new URL(source.url);
      if (["http:", "https:"].includes(parsed.protocol)) target = parsed.href;
    } catch { /* 无效来源只显示文字 */ }
    if (target) {
      const link = textNode("a", sourceText(source), "source-link");
      link.href = target;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      line.append(link);
    } else {
      line.textContent = sourceText(source);
    }
    container.append(line);
  }
}

function renderEvidence(items) {
  elements.evidence.replaceChildren();
  if (!items.length) {
    elements.evidence.append(textNode("p", "本次没有可展示的原文证据。", "muted"));
    return;
  }
  for (const item of items) {
    const details = document.createElement("details");
    details.className = "evidence-card";
    details.id = `evidence-${item.evidence_id}`;
    details.append(textNode("summary", `[${item.evidence_id}] ${item.title}`));
    const body = textNode("div", item.text, "evidence-body");
    appendSources(body, item.sources);
    details.append(body);
    elements.evidence.append(details);
  }
}

function renderAnswerText(answer) {
  elements.answerText.replaceChildren();
  for (const part of (answer || "").split(/(\[E\d+\])/)) {
    if (/^\[E\d+\]$/.test(part)) {
      const id = part.slice(1, -1);
      const button = textNode("button", part, "citation-button");
      button.type = "button";
      button.addEventListener("click", () => {
        const target = document.getElementById(`evidence-${id}`);
        if (target) {
          target.open = true;
          target.scrollIntoView({ behavior: "smooth", block: "center" });
        }
      });
      elements.answerText.append(button);
    } else if (part) {
      elements.answerText.append(document.createTextNode(part));
    }
  }
}

function renderAnswer(payload) {
  elements.answerRegion.hidden = false;
  const scopes = { exhibit: "当前展项资料", collection: "本展馆已审核资料", unavailable: "未找到可用资料", conflict: "来源存在待核对冲突" };
  elements.answerScope.textContent = `检索范围：${scopes[payload.scope] || payload.scope}`;
  elements.answerText.replaceChildren();
  if (payload.answer) renderAnswerText(payload.answer);
  elements.answerMessage.textContent = payload.message || "";
  elements.answerRetry.hidden = !["model_unavailable", "unverified"].includes(payload.status);
  renderEvidence(payload.evidence || []);

  if (payload.conflict_sources?.length) {
    const card = textNode("div", "", "conflict-card");
    card.append(textNode("strong", "请同时核对以下来源"));
    appendSources(card, payload.conflict_sources);
    elements.evidence.append(card);
  }
  currentAnswerId = payload.answer_id || null;
  elements.feedback.hidden = !currentAnswerId;
  elements.feedback.reset();
  elements.feedbackStatus.textContent = "";
  setOfflineMode(offlineMode);
}

async function askQuestion() {
  const question = elements.question.value.trim();
  if (question.length < 2) {
    elements.answerRegion.hidden = false;
    elements.answerMessage.textContent = "请输入至少两个字的问题。";
    return;
  }
  if (!navigator.onLine) {
    elements.offline.hidden = false;
    elements.answerRegion.hidden = false;
    elements.answerMessage.textContent = "网络恢复后才能提交问题；已审核的基础讲解仍可阅读。";
    return;
  }
  elements.ask.disabled = true;
  elements.ask.textContent = "正在核对资料…";
  try {
    const response = await fetch("/api/public/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ org_slug: orgSlug, exhibit_slug: exhibitSlug, mode: currentMode, question }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail || `服务返回 ${response.status}`);
    renderAnswer(payload);
  } catch (error) {
    elements.answerRegion.hidden = false;
    const networkFailure = !navigator.onLine || error instanceof TypeError;
    if (networkFailure) {
      setOfflineMode(true);
      elements.answerMessage.textContent = "网络连接中断，问题已保留，恢复网络后可重试。";
    } else {
      elements.answerMessage.textContent = error instanceof Error ? error.message : "暂时无法完成讲解。";
    }
  } finally {
    elements.ask.textContent = "获取有据讲解";
    setOfflineMode(offlineMode);
  }
}

function handleLoadFailure({ error = null, responseStatus = null } = {}) {
  const networkFailure = OfflineCache.isNetworkFailure({
    online: navigator.onLine,
    error,
    responseStatus,
  });
  const decision = ExhibitCache.classifyLoadFailure({
    responseStatus,
    online: navigator.onLine,
    networkFailure,
    storage: localStorage,
    cacheKey,
  });
  if (decision.kind === "cached") {
    renderExhibit(decision.data, { offline: true });
    setOfflineMode(true);
    return;
  }
  showLoadError(
    networkFailure
      ? "当前离线，该展项尚未缓存。恢复网络后可重新加载。"
      : error instanceof Error ? error.message : "展项加载失败。",
  );
}

async function loadExhibit() {
  elements.loadError.hidden = true;
  try {
    const response = await fetch(`/api/public/exhibits/${encodeURIComponent(orgSlug)}/${encodeURIComponent(exhibitSlug)}`);
    if (response.status === 0) {
      handleLoadFailure({ responseStatus: response.status });
      return;
    }
    if (response.status === 404) {
      ExhibitCache.classifyLoadFailure({
        responseStatus: 404,
        online: navigator.onLine,
        networkFailure: false,
        storage: localStorage,
        cacheKey,
      });
      showLoadError("该展项尚未发布、已撤回或不存在。");
      return;
    }
    if (!response.ok) throw new Error("该展项尚未发布或不存在。");
    const data = await response.json();
    localStorage.setItem(cacheKey, JSON.stringify(data));
    const cachedResponse = response.headers.get("X-Railway-Cache") === "offline";
    renderExhibit(data, { offline: cachedResponse });
  } catch (error) {
    handleLoadFailure({ error });
  }
}

elements.ask.addEventListener("click", askQuestion);
elements.answerRetry.addEventListener("click", askQuestion);
elements.retry.addEventListener("click", loadExhibit);
window.addEventListener("offline", () => {
  setOfflineMode(true);
});
window.addEventListener("online", () => {
  loadExhibit();
});
elements.feedback.addEventListener("submit", async (event) => {
  event.preventDefault();
  const feedbackType = new FormData(elements.feedback).get("feedback_type");
  if (!feedbackType || !currentAnswerId) {
    elements.feedbackStatus.textContent = "请选择反馈类型。";
    return;
  }
  try {
    const response = await fetch("/api/public/feedback", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        answer_id: currentAnswerId,
        feedback_type: feedbackType,
        comment: $("#feedback-comment").value,
      }),
    });
    if (!response.ok) throw new Error("反馈提交失败");
    elements.feedbackStatus.textContent = "感谢反馈，已匿名提交。";
    elements.feedback.hidden = true;
  } catch {
    elements.feedbackStatus.textContent = "反馈提交失败，请检查网络后重试。";
  }
});

OfflineCache.registerServiceWorker(navigator);
loadExhibit();
