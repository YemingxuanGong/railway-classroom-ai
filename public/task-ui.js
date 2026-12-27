(function attachTaskUi(root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) root.TaskUI = api;
})(typeof window !== "undefined" ? window : null, function createTaskUi() {
  function latestVersion(sheet) {
    if (!Array.isArray(sheet.versions) || !sheet.versions.length) return null;
    return [...sheet.versions].sort((a, b) => a.version_number - b.version_number).at(-1);
  }
  function isExpired(value, now) {
    if (!value) return false;
    return new Date(value).getTime() <= now.getTime();
  }
  function mode(sheet, now = new Date()) {
    const latest = latestVersion(sheet);
    if (latest?.state === "draft") return isExpired(latest.expires_at, now) ? "expired" : "draft";
    if (sheet.active_version_id) {
      const active = (sheet.versions || []).find((version) => version.id === sheet.active_version_id);
      const expiresAt = active?.expires_at || sheet.expires_at;
      if (isExpired(expiresAt, now)) return "expired";
      return "active";
    }
    return "withdrawn";
  }
  function actionsFor(taskMode) {
    if (taskMode === "active") return ["preview", "copy", "qr", "withdraw"];
    if (taskMode === "draft") return ["publish"];
    return ["revise"];
  }
  function buildCreatePayload(input) {
    return {
      title: input.title.trim(),
      instructions: input.instructions.trim(),
      age_range: input.ageRange.trim(),
      expires_at: input.expiresAt || null,
      items: input.exhibits.filter((exhibit) => exhibit.checked).map((exhibit) => ({
        exhibit_id: exhibit.id,
        task_text: exhibit.taskText.trim(),
        selected_questions: exhibit.questions.filter((question) => question.checked).map((question) => question.text),
      })),
    };
  }
  function revisionPayload(sheet, now = new Date()) {
    const source = latestVersion(sheet);
    const previousExpiry = source.expires_at || sheet.expires_at || null;
    return {
      title: source.title,
      instructions: source.instructions,
      age_range: source.age_range,
      expires_at: isExpired(previousExpiry, now) ? null : previousExpiry,
      items: source.items.map((item) => ({
        exhibit_id: item.exhibit_id,
        task_text: item.task_text,
        selected_questions: [...(item.suggested_questions || [])],
      })),
    };
  }
  function reduceTaskAction(sheet, action, payload) {
    const next = structuredClone(sheet);
    next.versions = Array.isArray(next.versions) ? next.versions : [];
    const latest = latestVersion(next);
    if (action === "create") {
      next.versions.push({ id: "v1", version_number: 1, state: "draft", ...payload });
      next.state = "draft";
      return next;
    }
    if (action === "publish") {
      const target = next.versions.find((version) => version.id === payload.versionId) || latest;
      target.state = "published";
      next.active_version_id = target.id;
      next.expires_at = target.expires_at;
      next.state = "active";
      return next;
    }
    if (action === "withdraw") {
      const target = next.versions.find((version) => version.id === next.active_version_id);
      if (target) target.state = "withdrawn";
      next.active_version_id = null;
      next.state = "withdrawn";
      return next;
    }
    if (action === "revise") {
      const number = latest ? latest.version_number + 1 : 1;
      next.versions.push({ id: `v${number}`, version_number: number, state: "draft", ...payload });
      return next;
    }
    throw new Error(`Unknown task action: ${action}`);
  }
  return { mode, actionsFor, buildCreatePayload, revisionPayload, reduceTaskAction };
});
