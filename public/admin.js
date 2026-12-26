const loginForm = document.querySelector("#staff-login-form");
const workspace = document.querySelector("#workspace");
const accountLine = document.querySelector("#account-line");
const statusLine = document.querySelector("#status-line");
const orgSelect = document.querySelector("#org-select");
const logoutButton = document.querySelector("#logout-button");
const exhibitionList = document.querySelector("#exhibition-list");
const sourceList = document.querySelector("#source-list");
const versionList = document.querySelector("#content-versions");
const createExhibitForm = document.querySelector("#create-exhibit-form");
const createSourceForm = document.querySelector("#create-source-form");

let currentOrg = null;
let csrfToken = "";

function setStatus(text) {
  statusLine.textContent = text;
}

function parseCommaList(value) {
  return value.split(",").map((item) => item.trim()).filter(Boolean);
}

async function api(path, method = "GET", body = null) {
  const headers = { Accept: "application/json" };
  if (body !== null) headers["Content-Type"] = "application/json";
  if (method !== "GET" && csrfToken) headers["X-CSRF-Token"] = csrfToken;
  const response = await fetch(path, { method, headers, body: body ? JSON.stringify(body) : null });
  const payload = await response.json();
  if (!response.ok) {
    throw new Error(typeof payload.detail === "string" ? payload.detail : `请求失败 ${response.status}`);
  }
  return payload;
}

function addItem(container, title, detail) {
  const item = document.createElement("article");
  item.className = "item";
  const heading = document.createElement("strong");
  heading.textContent = title;
  const body = document.createElement("div");
  body.textContent = detail;
  item.append(heading, body);
  container.append(item);
}

function renderMemberships() {
  orgSelect.replaceChildren();
  window.memberships.forEach((membership) => {
    const option = document.createElement("option");
    option.value = membership.org_slug;
    option.textContent = `${membership.org_name}（${membership.role}）`;
    orgSelect.append(option);
  });
  if (window.memberships.length) {
    currentOrg = window.memberships[0].org_slug;
    orgSelect.value = currentOrg;
  }
}

async function refreshWorkspace() {
  if (!currentOrg) return;
  const base = `/api/staff/orgs/${currentOrg}`;
  exhibitionList.replaceChildren();
  sourceList.replaceChildren();
  const [exhibitions, sources] = await Promise.all([
    api(`${base}/exhibitions`),
    api(`${base}/sources`),
  ]);
  exhibitions.forEach((item) => addItem(exhibitionList, item.title, `slug: ${item.slug}`));
  sources.forEach((item) => addItem(sourceList, item.title, `${item.publisher} · ${item.review_state}`));
}

async function refreshIdentity() {
  try {
    const identity = await api("/api/staff/auth/me");
    csrfToken = identity.csrf_token;
    window.memberships = identity.memberships || [];
    accountLine.textContent = identity.email;
    loginForm.hidden = true;
    workspace.hidden = false;
    renderMemberships();
    await refreshWorkspace();
  } catch {
    window.memberships = [];
    csrfToken = "";
    accountLine.textContent = "请登录工作人员账号";
    loginForm.hidden = false;
    workspace.hidden = true;
  }
}

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const email = document.querySelector("#login-email").value;
  const password = document.querySelector("#login-password").value;
  setStatus("正在登录…");
  try {
    const identity = await api("/api/staff/auth/login", "POST", { email, password });
    csrfToken = identity.csrf_token;
    window.memberships = identity.memberships || [];
    accountLine.textContent = identity.email;
    loginForm.hidden = true;
    workspace.hidden = false;
    renderMemberships();
    await refreshWorkspace();
    setStatus("登录成功");
  } catch (error) {
    setStatus(error.message);
  }
});

logoutButton.addEventListener("click", async () => {
  try {
    await api("/api/staff/auth/logout", "POST", {});
  } finally {
    window.memberships = [];
    csrfToken = "";
    loginForm.hidden = false;
    workspace.hidden = true;
    setStatus("已退出");
  }
});

orgSelect.addEventListener("change", () => {
  currentOrg = orgSelect.value;
  refreshWorkspace().catch((error) => setStatus(error.message));
});

createExhibitForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const version = await api(`/api/staff/orgs/${currentOrg}/exhibits`, "POST", {
      zone_id: document.querySelector("#zone-id").value.trim(),
      slug: document.querySelector("#exhibit-slug").value.trim(),
      title: document.querySelector("#exhibit-title").value.trim(),
    });
    addItem(versionList, `草稿版本 ${version.version_number}`, version.id);
    setStatus("草稿已创建");
  } catch (error) {
    setStatus(error.message);
  }
});

createSourceForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const source = await api(`/api/staff/orgs/${currentOrg}/sources`, "POST", {
      title: document.querySelector("#source-title").value.trim(),
      publisher: document.querySelector("#source-publisher").value.trim(),
      url: document.querySelector("#source-url").value.trim(),
      published_on: document.querySelector("#source-published").value.trim(),
      accessed_on: document.querySelector("#source-accessed").value.trim(),
      rights_basis: document.querySelector("#source-rights").value.trim(),
    });
    addItem(sourceList, source.title, source.id);
    setStatus("来源已创建");
  } catch (error) {
    setStatus(error.message);
  }
});

function versionBody() {
  const body = {};
  for (const mode of ["public", "student", "advanced", "teacher"]) {
    const title = document.querySelector(`[data-mode="${mode}"][data-field="title"]`).value;
    const text = document.querySelector(`[data-mode="${mode}"][data-field="body"]`).value;
    body[mode] = { title, body: text, suggested_questions: parseCommaList(document.querySelector("#suggested-questions").value) };
  }
  return body;
}

document.querySelector("#save-version-button").addEventListener("click", async () => {
  const versionId = document.querySelector("#version-id").value.trim();
  const sourceIds = parseCommaList(document.querySelector("#source-ids").value);
  try {
    const version = await api(`/api/staff/orgs/${currentOrg}/versions/${versionId}`, "PUT", {
      body_json: versionBody(),
      contains_ai_draft: document.querySelector("#contains-ai").checked,
      source_ids: sourceIds.length ? sourceIds : null,
    });
    setStatus(`草稿已保存：${version.version_number}`);
  } catch (error) {
    setStatus(error.message);
  }
});

async function lifecycle(action, payload) {
  const versionId = document.querySelector("#review-version-id").value.trim();
  try {
    const version = await api(`/api/staff/orgs/${currentOrg}/versions/${versionId}/${action}`, "POST", payload);
    setStatus(`${action} 完成，状态：${version.state}`);
  } catch (error) {
    setStatus(error.message);
  }
}

document.querySelector("#submit-version-button").addEventListener("click", async () => {
  const versionId = document.querySelector("#version-id").value.trim();
  try {
    const version = await api(`/api/staff/orgs/${currentOrg}/versions/${versionId}/submit`, "POST", {});
    setStatus(`已提交审核：${version.state}`);
  } catch (error) {
    setStatus(error.message);
  }
});

document.querySelector("#approve-button").addEventListener("click", () => {
  lifecycle("approve", { comment: document.querySelector("#review-text").value.trim() });
});

document.querySelector("#withdraw-button").addEventListener("click", () => {
  lifecycle("withdraw", { reason: document.querySelector("#review-text").value.trim() });
});

document.querySelector("#restore-button").addEventListener("click", () => {
  lifecycle("restore", {});
});

refreshIdentity();
