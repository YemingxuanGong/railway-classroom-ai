/** 铁路小课堂第二阶段页面逻辑：健康检查与 BM25 资料检索。 */

const statusPill = document.querySelector("#service-status");
const serviceDetail = document.querySelector("#service-detail");
const documentTitle = document.querySelector("#document-title");
const retrievalForm = document.querySelector("#retrieval-form");
const questionInput = document.querySelector("#question-input");
const resultCount = document.querySelector("#result-count");
const retrieveButton = document.querySelector("#retrieve-button");
const retrievalFeedback = document.querySelector("#retrieval-feedback");
const resultsList = document.querySelector("#results-list");

function setOffline(message) {
  statusPill.textContent = "连接失败";
  statusPill.className = "status-pill offline";
  serviceDetail.textContent = message;
  documentTitle.textContent = "未能确认";
}

async function refreshHealth() {
  try {
    const response = await fetch("/api/health", { headers: { Accept: "application/json" } });
    if (!response.ok) {
      throw new Error(`服务返回 ${response.status}`);
    }

    const health = await response.json();
    if (health.status !== "ok" || !health.demo_document?.loaded) {
      throw new Error("返回内容不完整");
    }

    statusPill.textContent = "运行正常";
    statusPill.className = "status-pill online";
    serviceDetail.textContent = "/api/health 已响应";
    documentTitle.textContent = `${health.demo_document.title}（已载入）`;
  } catch (error) {
    const reason = error instanceof Error ? error.message : "未知错误";
    setOffline(`请确认后端已经启动：${reason}`);
  }
}

function createElement(tagName, className, text) {
  const element = document.createElement(tagName);
  if (className) {
    element.className = className;
  }
  if (text) {
    element.textContent = text;
  }
  return element;
}

function safeSourceUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === "http:" || url.protocol === "https:" ? url.href : null;
  } catch {
    return null;
  }
}

function renderSources(result) {
  const sourceList = createElement("ul", "source-list");
  for (const source of result.sources) {
    const item = createElement("li");
    const sourceUrl = safeSourceUrl(source.url);
    if (sourceUrl) {
      const link = createElement("a", "source-link", `${source.title} · ${source.publisher}`);
      link.href = sourceUrl;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      item.append(link);
    } else {
      item.textContent = `${source.title} · ${source.publisher}`;
    }
    sourceList.append(item);
  }
  return sourceList;
}

function renderResult(result, index) {
  const card = createElement("article", "result-card");
  const header = createElement("header", "result-header");
  const headingGroup = createElement("div");
  const meta = createElement("p", "result-meta", `${result.category} · ${result.document_title}`);
  const heading = createElement("h3", null, `${index + 1}. ${result.title}`);
  const score = createElement("span", "score-badge", `BM25 ${result.score.toFixed(4)}`);

  headingGroup.append(meta, heading);
  header.append(headingGroup, score);

  const passage = createElement("p", "result-passage", result.text);
  const matched = createElement(
    "p",
    "matched-terms",
    `命中词：${result.matched_terms.join("、")}`,
  );
  const sourceHeading = createElement("p", "source-heading", "参考来源");

  card.append(header, passage, matched, sourceHeading, renderSources(result));
  return card;
}

function showFeedback(message, state) {
  retrievalFeedback.textContent = message;
  retrievalFeedback.className = `retrieval-feedback ${state}`;
}

async function retrievePassages(question, topK) {
  resultsList.replaceChildren();
  retrieveButton.disabled = true;
  retrieveButton.textContent = "正在检索…";
  showFeedback("正在查找相关资料片段…", "loading");

  try {
    const response = await fetch("/api/retrieve", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ question, top_k: topK }),
    });
    const payload = await response.json();
    if (!response.ok) {
      throw new Error(payload.detail?.[0]?.msg || `服务返回 ${response.status}`);
    }

    if (payload.status === "insufficient_evidence") {
      showFeedback(payload.message, "warning");
      resultsList.append(createElement("p", "empty-result", "可以换用资料中出现过的铁路术语再试一次。"));
      return;
    }

    showFeedback(payload.message, "success");
    payload.results.forEach((result, index) => {
      resultsList.append(renderResult(result, index));
    });
  } catch (error) {
    const reason = error instanceof Error ? error.message : "未知错误";
    showFeedback(`检索失败：${reason}`, "error");
  } finally {
    retrieveButton.disabled = false;
    retrieveButton.textContent = "检索资料";
  }
}

retrievalForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const question = questionInput.value.trim();
  if (!question) {
    questionInput.focus();
    return;
  }
  retrievePassages(question, Number(resultCount.value));
});

document.querySelectorAll("[data-question]").forEach((button) => {
  button.addEventListener("click", () => {
    questionInput.value = button.dataset.question || "";
    retrievalForm.requestSubmit();
  });
});

refreshHealth();
