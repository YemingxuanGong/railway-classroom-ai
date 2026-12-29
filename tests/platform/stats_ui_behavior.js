const assert = require("node:assert/strict");
const path = require("node:path");

const ui = require(path.resolve(__dirname, "../../public/stats-ui.js"));

class FakeElement {
  constructor(tagName = "div") {
    this.tagName = tagName;
    this.children = [];
    this.listeners = new Map();
    this.value = "";
    this.hidden = false;
    this.className = "";
    this.dataset = {};
    this._textContent = "";
    this.innerHTMLWasWritten = false;
  }

  append(...children) {
    this.children.push(...children);
  }

  replaceChildren(...children) {
    this.children = [...children];
    this._textContent = "";
  }

  addEventListener(type, listener) {
    const listeners = this.listeners.get(type) || [];
    listeners.push(listener);
    this.listeners.set(type, listeners);
  }

  async dispatch(type, event = {}) {
    for (const listener of this.listeners.get(type) || []) {
      await listener(event);
    }
  }

  set textContent(value) {
    this._textContent = String(value);
    this.children = [];
  }

  get textContent() {
    return this._textContent;
  }

  set innerHTML(_value) {
    this.innerHTMLWasWritten = true;
  }

  allText() {
    return [this._textContent, ...this.children.map((child) => child.allText())].join("");
  }
}

const sampleStats = {
  totals: {
    exhibit_visits: 12,
    ai_calls: 9,
    retrieval_calls: 7,
    no_result_count: 5,
    evidence_miss_count: 3,
    model_no_result_count: 2,
    feedback_count: 3,
    task_page_opens: 4,
  },
  mode_usage: { public: 5, student: 3, advanced: 2, teacher: 1 },
  feedback_types: { helpful: 2, content_error: 1, unresolved: 0 },
  publication: { published: 4, pending_review: 2 },
  exhibits: [
    {
      title: "<img src=x onerror=alert(1)>",
      exhibition_title: "机车馆",
      zone_title: "蒸汽时代",
      visits: 6,
      modes: { public: 3, student: 1, advanced: 1, teacher: 1 },
    },
  ],
  start_date: "2026-12-01",
  end_date: "2026-12-31",
};

function createFlow(initialRole = "owner") {
  const document = { createElement: (tagName) => new FakeElement(tagName) };
  let role = initialRole;
  let organization = "hunan-demo";
  const requests = [];
  const statuses = [];
  const elements = {
    workspace: new FakeElement("section"),
    form: new FakeElement("form"),
    startDate: new FakeElement("input"),
    endDate: new FakeElement("input"),
    totals: new FakeElement("div"),
    modeUsage: new FakeElement("div"),
    feedbackTypes: new FakeElement("div"),
    publication: new FakeElement("div"),
    exhibits: new FakeElement("div"),
  };
  const controller = ui.createStatsController({
    api: async (requestPath) => {
      requests.push(requestPath);
      return sampleStats;
    },
    document,
    workspace: elements.workspace,
    form: elements.form,
    startDate: elements.startDate,
    endDate: elements.endDate,
    totals: elements.totals,
    modeUsage: elements.modeUsage,
    feedbackTypes: elements.feedbackTypes,
    publication: elements.publication,
    exhibits: elements.exhibits,
    getRole: () => role,
    getOrganization: () => organization,
    setStatus: (message) => statuses.push(message),
  });
  return {
    controller,
    elements,
    requests,
    statuses,
    setRole: (nextRole) => {
      role = nextRole;
    },
    setOrganization: (nextOrganization) => {
      organization = nextOrganization;
    },
  };
}

async function verifyDefaultLoad() {
  const flow = createFlow("owner");
  assert.equal(await flow.controller.refresh(), true);
  assert.deepEqual(flow.requests, ["/api/staff/orgs/hunan-demo/stats"]);
  assert.equal(flow.elements.startDate.value, "2026-12-01");
  assert.equal(flow.elements.endDate.value, "2026-12-31");
  assert.equal(flow.elements.totals.children[0].children[0].textContent, "12");
  assert.equal(flow.elements.totals.children[0].children[1].textContent, "展项访问量");
  assert.equal(flow.elements.modeUsage.children[1].children[0].textContent, "3");
  assert.match(flow.elements.exhibits.allText(), /机车馆 \/ 蒸汽时代/);
}

async function verifyCustomDateSubmit() {
  const flow = createFlow("teacher");
  flow.elements.startDate.value = "2026-11-01";
  flow.elements.endDate.value = "2026-11-30";
  const event = {
    prevented: false,
    preventDefault() {
      this.prevented = true;
    },
  };

  await flow.elements.form.dispatch("submit", event);

  assert.equal(event.prevented, true);
  assert.deepEqual(flow.requests, [
    "/api/staff/orgs/hunan-demo/stats?start_date=2026-11-01&end_date=2026-11-30",
  ]);
  assert.deepEqual(flow.statuses, ["匿名统计已刷新"]);
}

async function verifySafeRendering() {
  const flow = createFlow("reviewer");
  flow.controller.render(sampleStats);

  const table = flow.elements.exhibits.children[0];
  const row = table.children[1].children[0];
  assert.equal(row.children[0].textContent, "<img src=x onerror=alert(1)>");
  assert.equal(row.children[2].textContent, "6");
  assert.equal(row.children[0].children.length, 0);
  const elements = [
    flow.elements.totals,
    flow.elements.modeUsage,
    flow.elements.feedbackTypes,
    flow.elements.publication,
    flow.elements.exhibits,
    ...flow.elements.exhibits.children,
    row,
    ...row.children,
  ];
  assert.ok(elements.every((element) => element.innerHTMLWasWritten === false));
  assert.equal(
    flow.elements.totals.allText(),
    "12展项访问量9AI 问答次数7原文检索次数5无结果次数3资料未覆盖2模型证据不足3反馈数量4任务页面访问次数",
  );
}

async function verifyPermissionGate() {
  for (const role of ["editor", "visitor"]) {
    const flow = createFlow(role);
    assert.equal(flow.controller.syncVisibility(role), false);
    assert.equal(flow.elements.workspace.hidden, true);
    assert.equal(await flow.controller.refresh(), false);
    await flow.elements.form.dispatch("submit", { preventDefault() {} });
    assert.deepEqual(flow.requests, []);
    assert.deepEqual(flow.statuses, []);
    assert.deepEqual(flow.elements.totals.children, []);
    assert.deepEqual(flow.elements.exhibits.children, []);
  }
}

const scenarios = {
  default_load: verifyDefaultLoad,
  custom_date_submit: verifyCustomDateSubmit,
  safe_rendering: verifySafeRendering,
  permission_gate: verifyPermissionGate,
};

async function main() {
  const scenario = process.argv[2];
  if (!scenarios[scenario]) {
    throw new Error(`未知测试场景：${scenario || "空"}`);
  }
  await scenarios[scenario]();
  console.log(`${scenario}: ok`);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
