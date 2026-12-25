/** 铁路小课堂页面逻辑：资料检索与经过证据检查的 AI 问答。 */

const statusPill = document.querySelector("#service-status");
const serviceDetail = document.querySelector("#service-detail");
const documentTitle = document.querySelector("#demo-document-title");
const retrievalForm = document.querySelector("#retrieval-form");
const questionInput = document.querySelector("#question-input");
const resultCount = document.querySelector("#result-count");
const retrieveButton = document.querySelector("#retrieve-button");
const qaButton = document.querySelector("#qa-button");
const retrievalFeedback = document.querySelector("#retrieval-feedback");
const resultsList = document.querySelector("#results-list");
const answerPanel = document.querySelector("#answer-panel");
const answerContent = document.querySelector("#answer-content");
const uploadForm = document.querySelector("#upload-form");
const fileInput = document.querySelector("#file-input");
const documentTitleInput = document.querySelector("#document-title");
const sourceLabelInput = document.querySelector("#source-label");
const uploadButton = document.querySelector("#upload-button");
const uploadFeedback = document.querySelector("#upload-feedback");
const uploadedDocuments = document.querySelector("#uploaded-documents");

const MAX_DOCUMENTS = 3;
const MAX_FILE_BYTES = 300 * 1024;
const MAX_TOTAL_BYTES = 500 * 1024;
const MAX_FILE_CHARACTERS = 100_000;
const MAX_QUERY_CHARACTERS = 180_000;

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

function renderResult(result, index, citedIds = []) {
  const isCited = Boolean(result.evidence_id && citedIds.includes(result.evidence_id));
  const card = createElement("article", `result-card${isCited ? " cited" : ""}`);
  const header = createElement("header", "result-header");
  const headingGroup = createElement("div");
  const meta = createElement("p", "result-meta", `${result.category} · ${result.document_title}`);
  const prefix = result.evidence_id ? `${result.evidence_id} · ` : "";
  const heading = createElement("h3", null, `${index + 1}. ${prefix}${result.title}`);
  const score = createElement("span", "score-badge", `BM25 ${Number(result.score).toFixed(4)}`);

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

function renderAnswer(answer) {
  answerContent.replaceChildren();
  for (const part of answer.split(/(\[E\d+\])/)) {
    if (/^\[E\d+\]$/.test(part)) {
      answerContent.append(createElement("span", "answer-citation", part));
    } else if (part) {
      answerContent.append(document.createTextNode(part));
    }
  }
  answerPanel.hidden = false;
}

function showFeedback(message, state) {
  retrievalFeedback.textContent = message;
  retrievalFeedback.className = `retrieval-feedback ${state}`;
}

function clearPresentation() {
  resultsList.replaceChildren();
  answerContent.replaceChildren();
  answerPanel.hidden = true;
}

async function getQueryPassages() {
  if (!window.RailwayStorage) {
    return [];
  }
  return window.RailwayStorage.getQueryPassages();
}

function showUploadFeedback(message, state = "") {
  uploadFeedback.textContent = message;
  uploadFeedback.className = `upload-feedback${state ? ` ${state}` : ""}`;
}

function renderUploadedDocuments(documents) {
  uploadedDocuments.replaceChildren();
  if (!documents.length) {
    uploadedDocuments.append(createElement("p", "empty-document", "暂无个人资料。上传后会保存在当前浏览器中。"));
    return;
  }

  for (const documentRecord of documents) {
    const item = createElement("article", "uploaded-document");
    const details = createElement("div");
    const title = createElement("strong", null, documentRecord.title);
    const source = documentRecord.source_label || "未填写出处";
    const meta = createElement(
      "span",
      null,
      `${documentRecord.filename} · ${documentRecord.passages.length} 个片段 · ${source}`,
    );
    const deleteButton = createElement("button", "delete-document", "删除");
    deleteButton.type = "button";
    deleteButton.dataset.deleteDocument = documentRecord.document_id;

    details.append(title, meta);
    item.append(details, deleteButton);
    uploadedDocuments.append(item);
  }
}

async function refreshUploadedDocuments() {
  try {
    const documents = await window.RailwayStorage.listDocuments();
    renderUploadedDocuments(documents);
  } catch (error) {
    const reason = error instanceof Error ? error.message : "未知错误";
    renderUploadedDocuments([]);
    showUploadFeedback(`无法读取浏览器资料：${reason}`, "error");
  }
}

async function uploadLocalDocument() {
  const file = fileInput.files[0];
  if (!file) {
    showUploadFeedback("请先选择一个 TXT 或 Markdown 文件。", "error");
    return;
  }

  uploadButton.disabled = true;
  uploadButton.textContent = "正在解析…";
  showUploadFeedback("正在读取并解析文件，内容不会保存到服务器磁盘…");

  try {
    const suffix = file.name.toLowerCase().split(".").pop();
    if (!["txt", "md"].includes(suffix)) {
      throw new Error("只支持 TXT 和 .md 文件");
    }
    if (file.size > MAX_FILE_BYTES) {
      throw new Error("单份文件不能超过 300 KB");
    }

    const existingDocuments = await window.RailwayStorage.listDocuments();
    if (existingDocuments.length >= MAX_DOCUMENTS) {
      throw new Error("最多保存 3 份个人资料，请先删除旧资料");
    }
    const existingBytes = existingDocuments.reduce(
      (total, documentRecord) => total + (documentRecord.file_size || 0),
      0,
    );
    if (existingBytes + file.size > MAX_TOTAL_BYTES) {
      throw new Error("个人资料合计不能超过 500 KB");
    }

    const text = await file.text();
    if (!text.trim()) {
      throw new Error("文件内容为空");
    }
    if (text.length > MAX_FILE_CHARACTERS) {
      throw new Error("单份资料不能超过 100000 个字符");
    }

    const response = await fetch("/api/documents/parse", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({
        filename: file.name,
        title: documentTitleInput.value.trim(),
        source_label: sourceLabelInput.value.trim(),
        text,
      }),
    });
    const payload = await response.json();
    if (!response.ok) {
      throw new Error(errorMessage(payload, response));
    }

    const characterCount = payload.passages.reduce((total, passage) => total + passage.text.length, 0);
    const currentCharacters = existingDocuments.reduce(
      (total, documentRecord) =>
        total + (documentRecord.query_character_count ?? documentRecord.character_count ?? 0),
      0,
    );
    if (currentCharacters + characterCount > MAX_QUERY_CHARACTERS) {
      throw new Error("当前浏览器中的个人资料总长度过大，请删除旧资料后再试");
    }

    await window.RailwayStorage.saveDocument({
      ...payload,
      file_size: file.size,
      query_character_count: characterCount,
      created_at: Date.now(),
    });
    uploadForm.reset();
    await refreshUploadedDocuments();
    showUploadFeedback(`“${payload.title}”已保存在当前浏览器，可用于检索和问答。`, "success");
  } catch (error) {
    const reason = error instanceof Error ? error.message : "未知错误";
    showUploadFeedback(`上传失败：${reason}`, "error");
  } finally {
    uploadButton.disabled = false;
    uploadButton.textContent = "解析并保存在浏览器";
  }
}

function setBusy(isBusy, activeButton = null, loadingText = "") {
  retrieveButton.disabled = isBusy;
  qaButton.disabled = isBusy;
  retrieveButton.textContent = isBusy && activeButton === retrieveButton ? loadingText : "检索资料";
  qaButton.textContent = isBusy && activeButton === qaButton ? loadingText : "AI 有据回答";
}

function errorMessage(payload, response) {
  if (typeof payload.detail === "string") {
    return payload.detail;
  }
  if (Array.isArray(payload.detail) && payload.detail[0]?.msg) {
    return payload.detail[0].msg;
  }
  return `服务返回 ${response.status}`;
}

async function retrievePassages(question, topK) {
  clearPresentation();
  setBusy(true, retrieveButton, "正在检索…");
  showFeedback("正在查找相关资料片段…", "loading");

  try {
    const userPassages = await getQueryPassages();
    const response = await fetch("/api/retrieve", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ question, top_k: topK, user_passages: userPassages }),
    });
    const payload = await response.json();
    if (!response.ok) {
      throw new Error(errorMessage(payload, response));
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
    setBusy(false);
  }
}

async function answerWithEvidence(question, topK) {
  clearPresentation();
  setBusy(true, qaButton, "正在生成…");
  showFeedback("正在检查检索证据并请求模型…", "loading");

  try {
    const userPassages = await getQueryPassages();
    const response = await fetch("/api/qa", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ question, top_k: topK, user_passages: userPassages }),
    });
    const payload = await response.json();
    if (!response.ok) {
      const state = response.status === 503 ? "warning" : "error";
      showFeedback(errorMessage(payload, response), state);
      if (response.status === 503) {
        resultsList.append(createElement("p", "empty-result", "你仍可使用“检索资料”查看内置原文。"));
      }
      return;
    }

    if (payload.status === "answered") {
      renderAnswer(payload.answer);
      showFeedback(payload.message, "success");
    } else {
      showFeedback(payload.message, "warning");
    }

    payload.evidence.forEach((result, index) => {
      resultsList.append(renderResult(result, index, payload.citation_ids));
    });
    if (!payload.evidence.length) {
      resultsList.append(createElement("p", "empty-result", "没有达到证据门槛的资料，本次没有调用模型。"));
    }
  } catch (error) {
    const reason = error instanceof Error ? error.message : "未知错误";
    showFeedback(`问答失败：${reason}`, "error");
  } finally {
    setBusy(false);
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

qaButton.addEventListener("click", () => {
  const question = questionInput.value.trim();
  if (!question) {
    questionInput.focus();
    return;
  }
  answerWithEvidence(question, Number(resultCount.value));
});

document.querySelectorAll("[data-question]").forEach((button) => {
  button.addEventListener("click", () => {
    questionInput.value = button.dataset.question || "";
    retrievalForm.requestSubmit();
  });
});

fileInput.addEventListener("change", () => {
  const file = fileInput.files[0];
  if (file) {
    documentTitleInput.value = file.name.replace(/\.[^.]+$/, "");
  }
});

uploadForm.addEventListener("submit", (event) => {
  event.preventDefault();
  uploadLocalDocument();
});

uploadedDocuments.addEventListener("click", async (event) => {
  const deleteButton = event.target.closest("[data-delete-document]");
  if (!deleteButton) {
    return;
  }
  const documentId = deleteButton.dataset.deleteDocument;
  if (!window.confirm("删除后，这份资料不会再参与检索和问答。确定删除吗？")) {
    return;
  }
  try {
    await window.RailwayStorage.deleteDocument(documentId);
    await refreshUploadedDocuments();
    showUploadFeedback("个人资料已从当前浏览器删除。", "success");
  } catch (error) {
    const reason = error instanceof Error ? error.message : "未知错误";
    showUploadFeedback(`删除失败：${reason}`, "error");
  }
});

refreshHealth();
refreshUploadedDocuments();
