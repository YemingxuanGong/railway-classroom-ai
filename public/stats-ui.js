(function attachStatsUi(root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.StatsUI = api;
})(typeof globalThis !== "undefined" ? globalThis : this, () => {
  const allowedRoles = new Set(["owner", "teacher", "reviewer"]);

  function canViewStats(role) {
    return allowedRoles.has(role);
  }

  function shouldLoadStats(role, organization, hidden) {
    return canViewStats(role) && Boolean(organization) && hidden !== true;
  }

  function buildStatsPath(organization, startDate = "", endDate = "") {
    const params = new URLSearchParams();
    if (startDate) params.set("start_date", startDate);
    if (endDate) params.set("end_date", endDate);
    const query = params.toString();
    return `/api/staff/orgs/${encodeURIComponent(organization)}/stats${query ? `?${query}` : ""}`;
  }

  function numberOrZero(value) {
    const number = Number(value);
    return Number.isFinite(number) ? number : 0;
  }

  function buildStatsViewModel(stats = {}) {
    const totals = stats.totals || {};
    const modes = stats.mode_usage || {};
    const feedback = stats.feedback_types || {};
    const publication = stats.publication || {};
    return {
      totals: [
        ["展项访问量", numberOrZero(totals.exhibit_visits)],
        ["AI 问答次数", numberOrZero(totals.ai_calls)],
        ["原文检索次数", numberOrZero(totals.retrieval_calls)],
        ["无结果次数", numberOrZero(totals.no_result_count)],
        ["资料未覆盖", numberOrZero(totals.evidence_miss_count)],
        ["模型证据不足", numberOrZero(totals.model_no_result_count)],
        ["反馈数量", numberOrZero(totals.feedback_count)],
        ["任务页面访问次数", numberOrZero(totals.task_page_opens)],
      ],
      modeUsage: [
        ["大众版", numberOrZero(modes.public)],
        ["学生版", numberOrZero(modes.student)],
        ["深入版", numberOrZero(modes.advanced)],
        ["教师版", numberOrZero(modes.teacher)],
      ],
      feedbackTypes: [
        ["有帮助", numberOrZero(feedback.helpful)],
        ["内容有误", numberOrZero(feedback.content_error)],
        ["未解决", numberOrZero(feedback.unresolved)],
      ],
      publication: [
        ["当前已发布版本", numberOrZero(publication.published)],
        ["待审核版本", numberOrZero(publication.pending_review)],
      ],
      exhibits: (stats.exhibits || []).map((item) => ({
        title: String(item.title ?? ""),
        exhibition_title: String(item.exhibition_title ?? ""),
        zone_title: String(item.zone_title ?? ""),
        visits: numberOrZero(item.visits),
        modes: {
          public: numberOrZero(item.modes?.public),
          student: numberOrZero(item.modes?.student),
          advanced: numberOrZero(item.modes?.advanced),
          teacher: numberOrZero(item.modes?.teacher),
        },
      })),
      start_date: String(stats.start_date ?? ""),
      end_date: String(stats.end_date ?? ""),
    };
  }

  /**
   * 创建管理页统计区控制器。
   *
   * 将事件监听、角色判断、接口请求和 DOM 渲染放在一起，便于管理页直接使用，
   * 也便于用 Node 在无浏览器环境下验证完整交互流程。
   */
  function createStatsController(options) {
    const {
      api,
      document,
      workspace,
      form,
      startDate,
      endDate,
      totals,
      modeUsage,
      feedbackTypes,
      publication,
      exhibits,
      getRole,
      getOrganization,
      setStatus,
    } = options;

    function clear() {
      totals.replaceChildren();
      modeUsage.replaceChildren();
      feedbackTypes.replaceChildren();
      publication.replaceChildren();
      exhibits.replaceChildren();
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

    function renderExhibits(items) {
      exhibits.replaceChildren();
      if (!items.length) {
        const empty = document.createElement("p");
        empty.className = "hint";
        empty.textContent = "所选日期范围内暂无展项。";
        exhibits.append(empty);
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
      items.forEach((item) => {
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
      exhibits.append(table);
    }

    function render(stats) {
      const view = buildStatsViewModel(stats);
      renderStatCards(totals, view.totals);
      renderStatCards(modeUsage, view.modeUsage);
      renderStatCards(feedbackTypes, view.feedbackTypes);
      renderStatCards(publication, view.publication);
      renderExhibits(view.exhibits);
      if (!startDate.value && view.start_date) startDate.value = view.start_date;
      if (!endDate.value && view.end_date) endDate.value = view.end_date;
      return view;
    }

    async function refresh() {
      if (!shouldLoadStats(getRole(), getOrganization(), workspace.hidden)) {
        clear();
        return false;
      }
      try {
        const stats = await api(
          buildStatsPath(getOrganization(), startDate.value, endDate.value),
        );
        render(stats);
        return true;
      } catch (error) {
        clear();
        setStatus(error?.message || "匿名统计加载失败");
        return false;
      }
    }

    function syncVisibility(role) {
      const visible = canViewStats(role);
      workspace.hidden = !visible;
      if (!visible) clear();
      return visible;
    }

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (await refresh()) setStatus("匿名统计已刷新");
    });

    return { clear, refresh, render, syncVisibility };
  }

  return {
    canViewStats,
    shouldLoadStats,
    buildStatsPath,
    buildStatsViewModel,
    createStatsController,
  };
});
