/** 公开研学任务单：只读文字，不收集学生答案或身份。 */

const status = document.querySelector("#task-status");
const content = document.querySelector("#task-content");
const title = document.querySelector("#task-title");
const instructions = document.querySelector("#task-instructions");
const meta = document.querySelector("#task-meta");
const items = document.querySelector("#task-items");
const expiry = document.querySelector("#task-expiry");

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

async function loadTask() {
  const code = decodeURIComponent(location.pathname.split("/").filter(Boolean).pop() || "");
  try {
    const response = await fetch(`/api/public/tasks/${encodeURIComponent(code)}`, {
      headers: { Accept: "application/json" },
    });
    if (!response.ok) {
      throw new Error(response.status === 404 ? "任务单不存在、已撤回或已过期。" : "任务单暂时无法读取。");
    }
    const task = await response.json();
    meta.textContent = `${task.organization_name} · 版本 ${task.version_number} · ${task.age_range}`;
    title.textContent = task.title;
    instructions.textContent = task.instructions || "请根据页面中的展项问题完成观察。";
    items.replaceChildren();
    task.items.forEach((item) => items.append(renderItem(item)));
    expiry.textContent = task.expires_at ? `有效时间至：${new Date(task.expires_at).toLocaleString("zh-CN")}` : "长期有效";
    status.hidden = true;
    content.hidden = false;
  } catch (error) {
    status.textContent = error instanceof Error ? error.message : "任务单读取失败。";
    status.className = "error";
    content.hidden = true;
  }
}

loadTask();
