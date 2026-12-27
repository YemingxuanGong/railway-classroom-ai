const loginForm = document.querySelector("#staff-login-form");
const workspace = document.querySelector("#workspace");
const accountLine = document.querySelector("#account-line");
const roleLine = document.querySelector("#current-role-line");
const statusLine = document.querySelector("#status-line");
const orgSelect = document.querySelector("#org-select");
const logoutButton = document.querySelector("#logout-button");
const exhibitionSelect = document.querySelector("#exhibition-select");
const zoneSelect = document.querySelector("#zone-select");
const exhibitSelect = document.querySelector("#exhibit-select");
const versionSelect = document.querySelector("#version-select");
const exhibitionList = document.querySelector("#exhibition-list");
const exhibitList = document.querySelector("#exhibit-list");
const sourceList = document.querySelector("#source-list");
const sourceOptions = document.querySelector("#source-options");
const versionList = document.querySelector("#content-versions");
const createExhibitionForm = document.querySelector("#exhibition-create-form");
const createZoneForm = document.querySelector("#zone-create-form");
const createExhibitForm = document.querySelector("#create-exhibit-form");
const createSourceForm = document.querySelector("#create-source-form");
const TaskUI = window.TaskUI;
const taskWorkspace = document.querySelector("#teacher-task-workspace");
const taskSheetForm = document.querySelector("#task-sheet-form");
const taskExhibitOptions = document.querySelector("#task-exhibit-options");
const taskSheetList = document.querySelector("#task-sheet-list");
const statsWorkspace = document.querySelector("#stats-workspace");
const statsFilterForm = document.querySelector("#stats-filter-form");
const statsStartDate = document.querySelector("#stats-start-date");
const statsEndDate = document.querySelector("#stats-end-date");
const statsTotals = document.querySelector("#stats-totals");
const statsModeUsage = document.querySelector("#stats-mode-usage");
const statsFeedbackTypes = document.querySelector("#stats-feedback-types");
const statsPublication = document.querySelector("#stats-publication");
const statsExhibits = document.querySelector("#stats-exhibits");

let currentOrg = null;
let currentRole = null;
let csrfToken = "";
let selectedExhibitionId = "";
let selectedZoneId = "";
let selectedExhibitId = "";
let selectedVersionId = "";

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
  const response = await fetch(path, {
    method,
    headers,
    body: body !== null ? JSON.stringify(body) : null,
  });
  const payload = await response.json();
  if (!response.ok) {
    const detail = typeof payload.detail === "string"
      ? payload.detail
      : payload.detail?.[0]?.msg || `请求失败 ${response.status}`;
    throw new Error(detail);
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
  return item;
}

function fillSelect(select, items, preferredId = "") {
  select.replaceChildren();
  for (const item of items) {
    const option = document.createElement("option");
    option.value = item.id;
    option.textContent = item.label;
    select.append(option);
  }
  if (!items.length) {
    const empty = document.createElement("option");
    empty.value = "";
    empty.textContent = "暂无";
    select.append(empty);
    select.value = "";
    return "";
  }
  const accepted = items.some((item) => item.id === preferredId);
  select.value = accepted ? preferredId : items[0].id;
  return select.value;
}

function clearStats() {
  statsTotals.replaceChildren();
  statsModeUsage.replaceChildren();
  statsFeedbackTypes.replaceChildren();
  statsPublication.replaceChildren();
  statsExhibits.replaceChildren();
}

function renderStatCards(container, entries) {
  container.replaceChildren();
  entries.forEach(([label, value]) => {
    const card = document.createElement("article");
    card.className = "stat-card";
    const number = document.createElement("strong");
    number.textContent = String(value ?? 0);
    const caption = document.createElement("span");
    caption.textContent = label;
    card.append(number, caption);
    container.append(card);
  });
}

function renderStatsExhibits(exhibits) {
  statsExhibits.replaceChildren();
  if (!exhibits.length) {
    const empty = document.createElement("p");
    empty.className = "hint";
    empty.textContent = "所选日期范围内暂无展项。";
    statsExhibits.append(empty);
    return;
  }
  const table = document.createElement("table");
  const head = document.createElement("thead");
  const headRow = document.createElement("tr");
  ["展项", "展馆 / 展区", "访问量", "大众版", "学生版", "深入版", "教师版"].forEach((label) => {
    const cell = document.createElement("th");
    cell.textContent = label;
    headRow.append(cell);
  });
  head.append(headRow);

  const body = document.createElement("tbody");
  exhibits.forEach((item) => {
    const row = document.createElement("tr");
    const values = [
      item.title,
      `${item.exhibition_title} / ${item.zone_title}`,
      item.visits,
      item.modes.public,
      item.modes.student,
      item.modes.advanced,
      item.modes.teacher,
    ];
    values.forEach((value) => {
      const cell = document.createElement("td");
      cell.textContent = String(value ?? 0);
      row.append(cell);
    });
    body.append(row);
  });
  table.append(head, body);
  statsExhibits.append(table);
}

function renderStats(stats) {
  const totals = stats.totals || {};
  renderStatCards(statsTotals, [
    ["展项访问量", totals.exhibit_visits],
    ["AI 问答次数", totals.ai_calls],
    ["原文检索次数", totals.retrieval_calls],
    ["无结果次数", totals.no_result_count],
    ["反馈数量", totals.feedback_count],
    ["任务页面访问次数", totals.task_page_opens],
  ]);
  const modes = stats.mode_usage || {};
  renderStatCards(statsModeUsage, [
    ["大众版", modes.public],
    ["学生版", modes.student],
    ["深入版", modes.advanced],
    ["教师版", modes.teacher],
  ]);
  const feedback = stats.feedback_types || {};
  renderStatCards(statsFeedbackTypes, [
    ["有帮助", feedback.helpful],
    ["内容有误", feedback.content_error],
    ["未解决", feedback.unresolved],
  ]);
  const publication = stats.publication || {};
  renderStatCards(statsPublication, [
    ["当前已发布版本", publication.published],
    ["待审核版本", publication.pending_review],
  ]);
  renderStatsExhibits(stats.exhibits || []);
  if (!statsStartDate.value && stats.start_date) statsStartDate.value = stats.start_date;
  if (!statsEndDate.value && stats.end_date) statsEndDate.value = stats.end_date;
}

async function refreshStats() {
  if (!currentOrg || statsWorkspace.hidden) {
    clearStats();
    return false;
  }
  const params = new URLSearchParams();
  if (statsStartDate.value) params.set("start_date", statsStartDate.value);
  if (statsEndDate.value) params.set("end_date", statsEndDate.value);
  const query = params.toString() ? `?${params.toString()}` : "";
  try {
    const stats = await api(`/api/staff/orgs/${currentOrg}/stats${query}`);
    renderStats(stats);
    return true;
  } catch (error) {
    clearStats();
    setStatus(error.message);
    return false;
  }
}

function membershipForOrg(slug) {
  return (window.memberships || []).find((item) => item.org_slug === slug) || null;
}

function applyRoleVisibility() {
  const editor = currentRole === "owner" || currentRole === "editor";
  const reviewer = currentRole === "owner" || currentRole === "reviewer";
  document.querySelectorAll(".editor-only").forEach((element) => {
    element.hidden = !editor;
  });
  document.querySelectorAll(".reviewer-only").forEach((element) => {
    element.hidden = !reviewer;
  });
  document.querySelectorAll(".source-creator").forEach((element) => {
    element.hidden = !reviewer;
  });
  document.querySelectorAll(".version-edit-input").forEach((element) => {
    element.disabled = !editor;
  });
  const canManageTasks = currentRole === "teacher" || currentRole === "owner";
  taskWorkspace.hidden = !canManageTasks;
  const canViewStats = ["owner", "teacher", "reviewer"].includes(currentRole);
  statsWorkspace.hidden = !canViewStats;
  if (!canViewStats) clearStats();
  workspace.dataset.role = currentRole || "";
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
    currentRole = window.memberships[0].role;
    orgSelect.value = currentOrg;
  }
}

function renderExhibitions(exhibitions) {
  exhibitionList.replaceChildren();
  exhibitions.forEach((item) => addItem(exhibitionList, item.title, `标识：${item.slug}`));
  return fillSelect(
    exhibitionSelect,
    exhibitions.map((item) => ({ id: item.id, label: item.title })),
    selectedExhibitionId,
  );
}

function renderSources(sources) {
  sourceList.replaceChildren();
  const retained = new Set(
    Array.from(sourceOptions.querySelectorAll("[data-source-option]:checked")).map((input) => input.value),
  );
  sourceOptions.replaceChildren();
  const legend = document.createElement("legend");
  legend.textContent = "已审核来源";
  sourceOptions.append(legend);

  sources.forEach((source) => {
    addItem(sourceList, source.title, `${source.publisher} · ${source.review_state}`);
    if (source.review_state !== "approved") return;
    const label = document.createElement("label");
    label.className = "source-option";
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.value = source.id;
    checkbox.dataset.sourceOption = source.id;
    checkbox.checked = retained.has(source.id);
    const text = document.createElement("span");
    text.textContent = `${source.title} · ${source.publisher}`;
    label.append(checkbox, text);
    sourceOptions.append(label);
  });
}

function renderExhibits(exhibits) {
  exhibitList.replaceChildren();
  exhibits.forEach((item) => {
    const card = addItem(
      exhibitList,
      item.title,
      `标识：${item.slug} · 最新版本：${item.latest_version_id || "暂无"}`,
    );
    if (item.published_version_id) {
      const qrLink = document.createElement("a");
      qrLink.href = `/api/staff/orgs/${currentOrg}/exhibits/${item.id}/qr.svg`;
      qrLink.target = "_blank";
      qrLink.rel = "noopener";
      qrLink.textContent = "下载二维码 SVG";
      card.append(qrLink);
    }
  });
  return fillSelect(
    exhibitSelect,
    exhibits.map((item) => ({ id: item.id, label: item.title })),
    selectedExhibitId,
  );
}

function renderVersions(versions) {
  versionList.replaceChildren();
  versions.forEach((version) => {
    addItem(
      versionList,
      `版本 ${version.version_number} · ${version.state}`,
      `创建时间：${version.created_at || "未知"}`,
    );
  });
  return fillSelect(
    versionSelect,
    versions.map((version) => ({
      id: version.id,
      label: `版本 ${version.version_number}（${version.state}）`,
    })),
    selectedVersionId,
  );
}

function populateVersion(version) {
  const body = version.body_json || {};
  for (const mode of ["public", "student", "advanced", "teacher"]) {
    const modeContent = body[mode] || {};
    document.querySelector(`[data-mode="${mode}"][data-field="title"]`).value = modeContent.title || "";
    document.querySelector(`[data-mode="${mode}"][data-field="body"]`).value = modeContent.body || "";
    document.querySelector(`[data-mode="${mode}"][data-field="suggested-questions"]`).value =
      (modeContent.suggested_questions || []).join(", ");
  }
  document.querySelector("#contains-ai").checked = Boolean(version.contains_ai_draft);
}

async function loadVersion(versionId) {
  selectedVersionId = versionId;
  if (!versionId || !currentOrg) {
    populateVersion({});
    return;
  }
  try {
    const version = await api(`/api/staff/orgs/${currentOrg}/versions/${versionId}`);
    populateVersion(version);
  } catch (error) {
    setStatus(error.message);
  }
}

async function loadVersions(exhibitId, preferredVersionId = "") {
  if (!exhibitId) {
    selectedExhibitId = "";
    selectedVersionId = renderVersions([]);
    await loadVersion("");
    return;
  }
  const versions = await api(`/api/staff/orgs/${currentOrg}/exhibits/${exhibitId}/versions`);
  selectedExhibitId = exhibitId;
  selectedVersionId = renderVersions(versions);
  if (preferredVersionId && versions.some((version) => version.id === preferredVersionId)) {
    selectedVersionId = preferredVersionId;
    versionSelect.value = preferredVersionId;
  }
  await loadVersion(selectedVersionId);
}

async function loadExhibits(zoneId, preferredExhibitId = "", preferredVersionId = "") {
  if (!zoneId) {
    selectedZoneId = "";
    selectedExhibitId = renderExhibits([]);
    await loadVersions("");
    return;
  }
  const exhibits = await api(`/api/staff/orgs/${currentOrg}/zones/${zoneId}/exhibits`);
  selectedZoneId = zoneId;
  selectedExhibitId = renderExhibits(exhibits);
  if (preferredExhibitId && exhibits.some((item) => item.id === preferredExhibitId)) {
    selectedExhibitId = preferredExhibitId;
    exhibitSelect.value = preferredExhibitId;
  }
  await loadVersions(selectedExhibitId, preferredVersionId);
}

async function loadZones(exhibitionId, preferredZoneId = "", preferredExhibitId = "", preferredVersionId = "") {
  if (!exhibitionId) {
    selectedExhibitionId = "";
    selectedZoneId = fillSelect(zoneSelect, [], "");
    await loadExhibits("", preferredExhibitId, preferredVersionId);
    return;
  }
  const zones = await api(`/api/staff/orgs/${currentOrg}/exhibitions/${exhibitionId}/zones`);
  selectedExhibitionId = exhibitionId;
  selectedZoneId = fillSelect(
    zoneSelect,
    zones.map((zone) => ({ id: zone.id, label: zone.title })),
    preferredZoneId,
  );
  await loadExhibits(selectedZoneId, preferredExhibitId, preferredVersionId);
}

function renderTaskExhibitOptions(exhibits) {
  taskExhibitOptions.replaceChildren();
  const legend = document.createElement("legend");
  legend.textContent = "选择已发布展项与问题";
  taskExhibitOptions.append(legend);
  if (!exhibits.length) {
    const empty = document.createElement("p");
    empty.textContent = "当前机构还没有已发布展项。";
    taskExhibitOptions.append(empty);
    return;
  }
  exhibits.forEach((item) => {
    const card = document.createElement("div");
    card.className = "task-exhibit-option";
    const label = document.createElement("label");
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.dataset.taskExhibit = item.id;
    label.append(checkbox, document.createTextNode(` ${item.title}`));

    const taskLabel = document.createElement("label");
    taskLabel.textContent = "观察任务";
    const taskText = document.createElement("textarea");
    taskText.className = "task-item-text";
    taskText.maxLength = 500;
    taskText.value = `观察“${item.title}”，结合展项内容完成记录。`;
    taskLabel.append(taskText);

    const questions = document.createElement("fieldset");
    const questionLegend = document.createElement("legend");
    questionLegend.textContent = "选择要展示的推荐问题";
    questions.append(questionLegend);
    item.suggested_questions.forEach((question) => {
      const questionLabel = document.createElement("label");
      const questionCheckbox = document.createElement("input");
      questionCheckbox.type = "checkbox";
      questionCheckbox.className = "task-question-checkbox";
      questionCheckbox.value = question;
      questionLabel.append(questionCheckbox, document.createTextNode(` ${question}`));
      questions.append(questionLabel);
    });
    card.append(label, taskLabel, questions);
    taskExhibitOptions.append(card);
  });
}

function renderTaskSheets(sheets) {
  taskSheetList.replaceChildren();
  if (!sheets.length) {
    addItem(taskSheetList, "暂无任务单", "创建后可由教师复制链接或下载任务二维码。");
    return;
  }
  sheets.forEach((sheet) => {
    const latest = sheet.versions[sheet.versions.length - 1];
    const taskMode = TaskUI.mode(sheet);
    const modeLabel = {
      active: "已发布",
      draft: "草稿待发布",
      expired: "已过期",
      withdrawn: "已撤回",
    }[taskMode] || "不可用";
    const item = addItem(
      taskSheetList,
      latest?.title || "未命名任务单",
      `活动码：${sheet.activity_code} · 状态：${modeLabel}`,
    );
    const actions = document.createElement("div");
    actions.className = "task-actions";
    const publicPath = `/task/${sheet.activity_code}`;
    TaskUI.actionsFor(taskMode).forEach((action) => {
      if (action === "preview") {
        const preview = document.createElement("a");
        preview.href = publicPath;
        preview.target = "_blank";
        preview.rel = "noopener";
        preview.textContent = "预览/打印";
        actions.append(preview);
      } else if (action === "copy") {
        const copy = document.createElement("button");
        copy.type = "button";
        copy.textContent = "复制链接";
        copy.addEventListener("click", async () => {
          try {
            await navigator.clipboard.writeText(`${window.location.origin}${publicPath}`);
            setStatus("任务单链接已复制");
          } catch {
            setStatus("复制失败，请打开预览页面后复制地址");
          }
        });
        actions.append(copy);
      } else if (action === "qr") {
        const qr = document.createElement("a");
        qr.href = `/api/staff/orgs/${currentOrg}/task-sheets/${sheet.id}/qr.svg`;
        qr.target = "_blank";
        qr.rel = "noopener";
        qr.textContent = "下载任务二维码";
        actions.append(qr);
      } else if (action === "withdraw") {
        const withdraw = document.createElement("button");
        withdraw.type = "button";
        withdraw.textContent = "撤回任务单";
        withdraw.addEventListener("click", async () => {
          try {
            await api(`/api/staff/orgs/${currentOrg}/task-sheets/${sheet.id}/withdraw`, "POST", {});
            await refreshTaskWorkspace();
            setStatus("任务单已撤回");
          } catch (error) {
            setStatus(error.message);
          }
        });
        actions.append(withdraw);
      } else if (action === "publish") {
        const publish = document.createElement("button");
        publish.type = "button";
        publish.textContent = "发布任务单";
        publish.addEventListener("click", async () => {
          try {
            await api(
              `/api/staff/orgs/${currentOrg}/task-sheets/${sheet.id}/publish`,
              "POST",
              { version_id: latest.id },
            );
            await refreshTaskWorkspace();
            setStatus("任务单已发布");
          } catch (error) {
            setStatus(error.message);
          }
        });
        actions.append(publish);
      } else if (action === "revise") {
        const revise = document.createElement("button");
        revise.type = "button";
        revise.textContent = "创建新修订";
        revise.addEventListener("click", async () => {
          try {
            await api(
              `/api/staff/orgs/${currentOrg}/task-sheets/${sheet.id}/revisions`,
              "POST",
              TaskUI.revisionPayload(sheet),
            );
            await refreshTaskWorkspace();
            setStatus("新修订草稿已创建，可继续发布");
          } catch (error) {
            setStatus(error.message);
          }
        });
        actions.append(revise);
      }
    });
    item.append(actions);
  });
}

async function refreshTaskWorkspace() {
  if (!currentOrg || !(currentRole === "teacher" || currentRole === "owner")) {
    taskExhibitOptions.replaceChildren();
    taskSheetList.replaceChildren();
    return;
  }
  const base = `/api/staff/orgs/${currentOrg}`;
  try {
    const [exhibits, sheets] = await Promise.all([
      api(`${base}/published-exhibits`),
      api(`${base}/task-sheets`),
    ]);
    renderTaskExhibitOptions(exhibits);
    renderTaskSheets(sheets);
  } catch (error) {
    setStatus(error.message);
  }
}

async function refreshWorkspace(preferred = {}) {
  if (!currentOrg) return;
  const membership = membershipForOrg(currentOrg);
  currentRole = membership?.role || null;
  roleLine.textContent = `当前角色：${currentRole || "未知"}`;
  applyRoleVisibility();
  if (currentRole === "teacher") {
    exhibitionList.replaceChildren();
    sourceList.replaceChildren();
    sourceOptions.replaceChildren();
    exhibitList.replaceChildren();
    versionList.replaceChildren();
    fillSelect(exhibitionSelect, [], "");
    fillSelect(zoneSelect, [], "");
    fillSelect(exhibitSelect, [], "");
    fillSelect(versionSelect, [], "");
    await Promise.all([refreshTaskWorkspace(), refreshStats()]);
    setStatus("教师账号可使用研学任务工作区。");
    return;
  }

  const base = `/api/staff/orgs/${currentOrg}`;
  const [exhibitions, sources] = await Promise.all([
    api(`${base}/exhibitions`),
    api(`${base}/sources`),
  ]);
  renderSources(sources);
  const exhibitionId = renderExhibitions(exhibitions);
  if (preferred.exhibitionId && exhibitions.some((item) => item.id === preferred.exhibitionId)) {
    exhibitionSelect.value = preferred.exhibitionId;
  }
  await loadZones(
    exhibitionSelect.value,
    preferred.zoneId || selectedZoneId,
    preferred.exhibitId || selectedExhibitId,
    preferred.versionId || selectedVersionId,
  );
  await Promise.all([refreshTaskWorkspace(), refreshStats()]);
}

function applyIdentity(identity) {
  csrfToken = identity.csrf_token;
  window.memberships = identity.memberships || [];
  accountLine.textContent = identity.email;
  loginForm.hidden = true;
  workspace.hidden = false;
  renderMemberships();
}

async function refreshIdentity() {
  try {
    const identity = await api("/api/staff/auth/me");
    applyIdentity(identity);
    await refreshWorkspace();
  } catch {
    window.memberships = [];
    csrfToken = "";
    accountLine.textContent = "请登录工作人员账号";
    roleLine.textContent = "";
    loginForm.hidden = false;
    workspace.hidden = true;
  }
}

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  setStatus("正在登录…");
  try {
    const identity = await api("/api/staff/auth/login", "POST", {
      email: document.querySelector("#login-email").value,
      password: document.querySelector("#login-password").value,
    });
    applyIdentity(identity);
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

orgSelect.addEventListener("change", async () => {
  currentOrg = orgSelect.value;
  selectedExhibitionId = "";
  selectedZoneId = "";
  selectedExhibitId = "";
  selectedVersionId = "";
  try {
    await refreshWorkspace();
  } catch (error) {
    setStatus(error.message);
  }
});

exhibitionSelect.addEventListener("change", async () => {
  selectedZoneId = "";
  selectedExhibitId = "";
  selectedVersionId = "";
  try {
    await loadZones(exhibitionSelect.value);
  } catch (error) {
    setStatus(error.message);
  }
});

zoneSelect.addEventListener("change", async () => {
  selectedExhibitId = "";
  selectedVersionId = "";
  try {
    await loadExhibits(zoneSelect.value);
  } catch (error) {
    setStatus(error.message);
  }
});

exhibitSelect.addEventListener("change", async () => {
  try {
    await loadVersions(exhibitSelect.value);
  } catch (error) {
    setStatus(error.message);
  }
});

versionSelect.addEventListener("change", async () => {
  await loadVersion(versionSelect.value);
});

createExhibitionForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const exhibition = await api(`/api/staff/orgs/${currentOrg}/exhibitions`, "POST", {
      slug: document.querySelector("#exhibition-slug").value.trim(),
      title: document.querySelector("#exhibition-title").value.trim(),
    });
    createExhibitionForm.reset();
    await refreshWorkspace({ exhibitionId: exhibition.id });
    setStatus("展馆已创建");
  } catch (error) {
    setStatus(error.message);
  }
});

createZoneForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const exhibitionId = exhibitionSelect.value;
  if (!exhibitionId) {
    setStatus("请先创建并选择展馆");
    return;
  }
  try {
    const zone = await api(
      `/api/staff/orgs/${currentOrg}/exhibitions/${exhibitionId}/zones`,
      "POST",
      {
        slug: document.querySelector("#zone-slug").value.trim(),
        title: document.querySelector("#zone-title").value.trim(),
      },
    );
    createZoneForm.reset();
    await refreshWorkspace({ exhibitionId, zoneId: zone.id });
    setStatus("展区已创建");
  } catch (error) {
    setStatus(error.message);
  }
});

createExhibitForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const zoneId = zoneSelect.value;
  if (!zoneId) {
    setStatus("请先创建并选择展区");
    return;
  }
  try {
    const version = await api(`/api/staff/orgs/${currentOrg}/exhibits`, "POST", {
      zone_id: zoneId,
      slug: document.querySelector("#exhibit-slug").value.trim(),
      title: document.querySelector("#exhibit-title").value.trim(),
    });
    createExhibitForm.reset();
    await refreshWorkspace({
      exhibitionId: exhibitionSelect.value,
      zoneId,
      exhibitId: version.exhibit_id,
      versionId: version.id,
    });
    setStatus("展项草稿已创建");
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
    createSourceForm.reset();
    await refreshWorkspace({
      exhibitionId: exhibitionSelect.value,
      zoneId: zoneSelect.value,
      exhibitId: exhibitSelect.value,
      versionId: selectedVersionId,
    });
    setStatus(`来源“${source.title}”已创建`);
  } catch (error) {
    setStatus(error.message);
  }
});

function versionBody() {
  const body = {};
  for (const mode of ["public", "student", "advanced", "teacher"]) {
    const title = document.querySelector(`[data-mode="${mode}"][data-field="title"]`).value;
    const text = document.querySelector(`[data-mode="${mode}"][data-field="body"]`).value;
    body[mode] = {
      title,
      body: text,
      suggested_questions: parseCommaList(
        document.querySelector(`[data-mode="${mode}"][data-field="suggested-questions"]`).value,
      ),
    };
  }
  return body;
}

function currentCoordinates(versionId = selectedVersionId) {
  return {
    exhibitionId: exhibitionSelect.value,
    zoneId: zoneSelect.value,
    exhibitId: exhibitSelect.value,
    versionId,
  };
}

document.querySelector("#save-version-button").addEventListener("click", async () => {
  if (!selectedVersionId) {
    setStatus("请先选择内容版本");
    return;
  }
  const sourceIds = Array.from(
    sourceOptions.querySelectorAll("[data-source-option]:checked"),
  ).map((input) => input.value);
  try {
    const version = await api(
      `/api/staff/orgs/${currentOrg}/versions/${selectedVersionId}`,
      "PUT",
      {
        body_json: versionBody(),
        contains_ai_draft: document.querySelector("#contains-ai").checked,
        source_ids: sourceIds,
      },
    );
    await refreshWorkspace(currentCoordinates(version.id));
    setStatus(`草稿已保存：${version.version_number}`);
  } catch (error) {
    setStatus(error.message);
  }
});

async function transition(action, payload, label) {
  if (!selectedVersionId) {
    setStatus("请先选择内容版本");
    return;
  }
  try {
    const version = await api(
      `/api/staff/orgs/${currentOrg}/versions/${selectedVersionId}/${action}`,
      "POST",
      payload,
    );
    await refreshWorkspace(currentCoordinates(version.id));
    setStatus(`${label}，状态：${version.state}`);
  } catch (error) {
    setStatus(error.message);
  }
}

document.querySelector("#submit-version-button").addEventListener("click", () => {
  transition("submit", {}, "已提交审核");
});

document.querySelector("#approve-button").addEventListener("click", () => {
  transition("approve", { comment: document.querySelector("#review-text").value.trim() }, "审核完成");
});

document.querySelector("#withdraw-button").addEventListener("click", () => {
  transition("withdraw", { reason: document.querySelector("#review-text").value.trim() }, "已撤回");
});

document.querySelector("#restore-button").addEventListener("click", () => {
  transition("restore", {}, "已恢复为新草稿");
});

document.querySelector("#revise-button").addEventListener("click", () => {
  transition("revise", {}, "已创建修订草稿");
});

statsFilterForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (await refreshStats()) setStatus("匿名统计已刷新");
});

taskSheetForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const exhibits = Array.from(taskExhibitOptions.querySelectorAll(".task-exhibit-option")).map((card) => {
    const checkbox = card.querySelector("[data-task-exhibit]");
    return {
      id: checkbox.dataset.taskExhibit,
      checked: checkbox.checked,
      taskText: card.querySelector(".task-item-text").value,
      questions: Array.from(card.querySelectorAll(".task-question-checkbox")).map((question) => ({
        text: question.value,
        checked: question.checked,
      })),
    };
  });
  const expiresValue = document.querySelector("#task-expires-at").value;
  const payload = TaskUI.buildCreatePayload({
    title: document.querySelector("#task-sheet-title").value,
    instructions: document.querySelector("#task-sheet-instructions").value,
    ageRange: document.querySelector("#task-age-range").value,
    expiresAt: expiresValue ? new Date(expiresValue).toISOString() : null,
    exhibits,
  });
  if (!payload.items.length) {
    setStatus("请至少选择一个已发布展项");
    return;
  }
  try {
    const sheet = await api(`/api/staff/orgs/${currentOrg}/task-sheets`, "POST", payload);
    taskSheetForm.reset();
    document.querySelector("#task-age-range").value = "全年龄";
    await refreshTaskWorkspace();
    setStatus(`任务单“${sheet.versions[0].title}”草稿已创建`);
  } catch (error) {
    setStatus(error.message);
  }
});

refreshIdentity();
