/** 公开研学任务单：只读文字，不收集学生答案或身份。 */

const status = document.querySelector("#task-status");
const content = document.querySelector("#task-content");
const title = document.querySelector("#task-title");
const instructions = document.querySelector("#task-instructions");
const meta = document.querySelector("#task-meta");
const items = document.querySelector("#task-items");
const expiry = document.querySelector("#task-expiry");
const offlineBanner = document.querySelector("#offline-banner");
const retryButton = document.querySelector("#task-retry");
const activityCode = decodeURIComponent(location.pathname.split("/").filter(Boolean).pop() || "");
const cacheKey = `railway-task:${activityCode}`;

let currentTask = null;
let offlineMode = !navigator.onLine;

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

function sourceLink(source) {
  const item = element("li");
  try {
    const url = new URL(source.url);
    if (!["http:", "https:"].includes(url.protocol)) throw new Error("invalid");
    const link = element("a", null, `${source.title} · ${source.publisher}`);
    link.href = url.href;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    item.append(link);
  } catch {
    item.textContent = `${source.title} · ${source.publisher}`;
  }
  return item;
}

function renderItem(item) {
  const card = element("li", "task-item");
  card.append(
    element("h3", null, item.title),
    element("p", "task-question", item.task_text),
  );
  if (item.suggested_questions?.length) {
    const list = element("ul", "task-suggestions");
    item.suggested_questions.forEach((question) => list.append(element("li", null, question)));
    card.append(list);
  }
  if (item.sources?.length) {
    const list = element("ul", "task-sources");
    item.sources.forEach((source) => list.append(sourceLink(source)));
    card.append(list);
  }
  return card;
}

function setOfflineState(offline) {
  offlineMode = Boolean(offline || !navigator.onLine);
  offlineBanner.hidden = !offlineMode;
  if (currentTask) {
    meta.textContent = [
      currentTask.organization_name,
      OfflineCache.taskVersionLabel(currentTask, offlineMode),
      currentTask.age_range,
    ].filter(Boolean).join(" · ");
  }
}

function showError(message, { retry = true, offline = false } = {}) {
  currentTask = null;
  offlineMode = offline || !navigator.onLine;
  meta.textContent = "";
  title.textContent = "";
  instructions.textContent = "";
  items.replaceChildren();
  expiry.textContent = "";
  content.hidden = true;
  status.hidden = false;
  status.className = "error";
  status.textContent = message;
  retryButton.hidden = !retry;
  offlineBanner.hidden = !offlineMode;
}

function renderTask(task, { offline = false } = {}) {
  currentTask = task;
  title.textContent = task.title;
  instructions.textContent = task.instructions || "请根据页面中的展项问题完成观察。";
  items.replaceChildren();
  task.items.forEach((item) => items.append(renderItem(item)));
  expiry.textContent = task.expires_at
    ? `有效时间至：${new Date(task.expires_at).toLocaleString("zh-CN")}`
    : "长期有效";
  status.hidden = true;
  status.className = "";
  content.hidden = false;
  retryButton.hidden = true;
  setOfflineState(offline);
}

function handleNetworkFailure() {
  const cached = OfflineCache.readStoredJson(localStorage, cacheKey);
  if (cached) {
    renderTask(cached, { offline: true });
    return;
  }
  showError("当前离线，该任务单尚未缓存。恢复网络后可重试。", { retry: true, offline: true });
}

async function loadTask() {
  retryButton.hidden = true;
  status.className = "";
  if (!currentTask) {
    status.hidden = false;
    status.textContent = "正在读取任务单…";
  }
  try {
    const response = await fetch(`/api/public/tasks/${encodeURIComponent(activityCode)}`, {
      headers: { Accept: "application/json" },
    });
    if (response.status === 0) {
      handleNetworkFailure();
      return;
    }
    if (response.status === 404) {
      OfflineCache.removeStoredValue(localStorage, cacheKey);
      showError("任务单不存在、已撤回或已过期。", { retry: false });
      return;
    }
    if (!response.ok) {
      showError(`任务单暂时无法读取（${response.status}）。`);
      return;
    }
    const task = await response.json();
    OfflineCache.writeStoredJson(localStorage, cacheKey, task);
    const cachedResponse = response.headers.get("X-Railway-Cache") === "offline";
    renderTask(task, { offline: cachedResponse });
  } catch (error) {
    const networkFailure = OfflineCache.isNetworkFailure({ online: navigator.onLine, error });
    if (networkFailure) {
      handleNetworkFailure();
      return;
    }
    showError(error instanceof Error ? error.message : "任务单读取失败。");
  }
}

retryButton.addEventListener("click", loadTask);
window.addEventListener("offline", () => setOfflineState(true));
window.addEventListener("online", () => loadTask());
OfflineCache.registerServiceWorker(navigator);
loadTask();
