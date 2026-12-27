import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_active_service_worker_cache_miss_falls_back_to_local_storage_while_online():
    script = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const policy = require('./public/offline-cache.js');
const sw = require('./public/sw.js');
const ExhibitCache = require('./public/exhibit-cache.js');

const origin = 'https://museum.example';

class MemoryCache {
  constructor(store) { this.store = store; }
  key(request) {
    if (typeof request === 'string') return new URL(request, origin).pathname;
    return new URL(request.url).pathname;
  }
  async match(request) {
    const value = this.store.get(this.key(request));
    return value ? value.clone() : undefined;
  }
  async put(request, response) { this.store.set(this.key(request), response.clone()); }
  async delete(request) { return this.store.delete(this.key(request)); }
  async addAll(urls) {
    urls.forEach((url) => this.store.set(url, new Response(`precache:${url}`, {status: 200})));
  }
}

async function activeWorker() {
  const stores = new Map();
  const caches = {
    async open(name) {
      if (!stores.has(name)) stores.set(name, new Map());
      return new MemoryCache(stores.get(name));
    },
    async keys() { return [...stores.keys()]; },
    async delete(name) { return stores.delete(name); },
  };
  const worker = sw.createServiceWorker({
    cacheStorage: caches,
    origin,
    fetchImpl: async () => { throw new TypeError('network unavailable'); },
  });
  await worker.install();
  return {worker, stores};
}

class FakeNode {
  constructor(tag = 'div') {
    this.tagName = String(tag).toUpperCase();
    this.children = [];
    this.hidden = false;
    this.disabled = false;
    this.textContent = '';
    this.className = '';
    this.dataset = {};
    this.listeners = new Map();
    this.classList = { toggle() {} };
    this.value = '';
    this.placeholder = '';
  }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = [...nodes]; }
  querySelectorAll() { return []; }
  querySelector() { return null; }
  addEventListener(type, handler) { this.listeners.set(type, handler); }
  reset() {}
  scrollIntoView() {}
}

function makeDocument(ids) {
  const nodes = new Map(ids.map((id) => [id, new FakeNode()]));
  return {
    querySelector(selector) {
      return selector.startsWith('#') ? nodes.get(selector.slice(1)) || null : null;
    },
    querySelectorAll() { return []; },
    getElementById(id) { return nodes.get(id) || null; },
    createElement(tag) { return new FakeNode(tag); },
    createTextNode(text) { const node = new FakeNode('#text'); node.textContent = text; return node; },
  };
}

function makeStorage(initial) {
  const values = new Map(Object.entries(initial));
  return {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, String(value)),
    removeItem: (key) => values.delete(key),
  };
}

function pageContext({ pathname, document, storage, fetchImpl }) {
  const window = {
    location: { pathname, origin },
    addEventListener() {},
  };
  const navigator = {
    onLine: true,
    serviceWorker: { register: async () => ({ active: { state: 'activated' } }) },
  };
  return vm.createContext({
    window,
    location: window.location,
    navigator,
    document,
    localStorage: storage,
    fetch: fetchImpl,
    OfflineCache: policy,
    ExhibitCache,
    URL,
    Request,
    Response,
    Headers,
    TypeError,
    console,
    setTimeout,
  });
}

function instrumentedPage(path, finalCall, promiseName) {
  const source = fs.readFileSync(path, 'utf8');
  const target = `${finalCall};`;
  const index = source.lastIndexOf(target);
  assert.ok(index >= 0, `missing ${target} in ${path}`);
  return source.slice(0, index) + `globalThis.${promiseName} = ${finalCall};` + source.slice(index + target.length);
}

async function runTaskPage(worker) {
  const cached = {
    activity_code: 'activity-1',
    organization_name: '铁路展馆',
    title: '缓存中的研学任务',
    instructions: '离线查看已审核任务。',
    age_range: '全年龄',
    expires_at: '2026-12-31T15:59:00Z',
    version_number: 2,
    items: [{title: '电力机车', task_text: '观察受电弓。', suggested_questions: [], sources: []}],
  };
  const document = makeDocument([
    'task-status', 'task-content', 'task-title', 'task-instructions',
    'task-meta', 'task-items', 'task-expiry', 'offline-banner', 'task-retry',
  ]);
  document.querySelector('#task-content').hidden = true;
  document.querySelector('#task-retry').hidden = true;
  document.querySelector('#offline-banner').hidden = true;
  const storage = makeStorage({'railway-task:activity-1': JSON.stringify(cached)});
  const fetchThroughWorker = async (input, init) => {
    const request = new Request(new URL(input, origin), init);
    return worker.handleRequest(request);
  };
  const context = pageContext({
    pathname: '/task/activity-1',
    document,
    storage,
    fetchImpl: fetchThroughWorker,
  });
  vm.runInContext(instrumentedPage('./public/task.js', 'loadTask()', '__loadTask'), context);
  await context.__loadTask;
  assert.equal(document.querySelector('#task-title').textContent, cached.title);
  assert.equal(document.querySelector('#task-content').hidden, false);
  assert.equal(document.querySelector('#offline-banner').hidden, false);
  assert.equal(document.querySelector('#task-status').hidden, true);
}

async function runExhibitPage(worker) {
  const cached = {
    organization: {slug: 'museum', name: '铁路展馆'},
    exhibit: {slug: 'pantograph', title: '受电弓', exhibition_title: '机车展', zone_title: '动力区'},
    content_version: 3,
    modes: {
      public: {title: '大众讲解', body: '缓存中的受电弓讲解。', suggested_questions: []},
      student: {title: '', body: '', suggested_questions: []},
      advanced: {title: '', body: '', suggested_questions: []},
      teacher: {title: '', body: '', suggested_questions: []},
    },
    sources: [],
  };
  const document = makeDocument([
    'exhibit-title', 'exhibit-path', 'organization-name', 'content-version',
    'mode-switcher', 'mode-content', 'suggested-questions', 'question-input',
    'ask-button', 'answer-region', 'answer-scope', 'answer-text', 'answer-message',
    'answer-retry', 'evidence-list', 'offline-banner', 'load-error', 'load-error-text',
    'retry-button', 'feedback-form', 'feedback-status', 'feedback-comment', 'privacy-note',
  ]);
  for (const id of ['answer-region', 'offline-banner', 'load-error', 'feedback-form']) {
    document.querySelector(`#${id}`).hidden = true;
  }
  const storage = makeStorage({
    'railway-exhibit:museum:pantograph': JSON.stringify(cached),
  });
  const fetchThroughWorker = async (input, init) => {
    const request = new Request(new URL(input, origin), init);
    return worker.handleRequest(request);
  };
  const context = pageContext({
    pathname: '/exhibit/museum/pantograph',
    document,
    storage,
    fetchImpl: fetchThroughWorker,
  });
  vm.runInContext(instrumentedPage('./public/exhibit.js', 'loadExhibit()', '__loadExhibit'), context);
  await context.__loadExhibit;
  assert.equal(document.querySelector('#exhibit-title').textContent, cached.exhibit.title);
  assert.equal(document.querySelector('#mode-content').children[1].textContent, cached.modes.public.body);
  assert.equal(document.querySelector('#offline-banner').hidden, false);
  assert.equal(document.querySelector('#load-error').hidden, true);
}

(async () => {
  const {worker, stores} = await activeWorker();
  const missingRequest = new Request(`${origin}/api/public/tasks/not-cached`);
  await assert.rejects(() => worker.handleRequest(missingRequest), /network unavailable/);
  assert.equal(stores.get(policy.DATA_CACHE)?.size || 0, 0);

  await runTaskPage(worker);
  await runExhibitPage(worker);

  assert.equal(policy.isNetworkFailure({online: true, responseStatus: 0}), true);
  assert.equal(ExhibitCache.classifyLoadFailure({
    responseStatus: 0,
    online: true,
    networkFailure: policy.isNetworkFailure({online: true, responseStatus: 0}),
    storage: makeStorage({'railway-exhibit:museum:pantograph': JSON.stringify({exhibit: {title: '受电弓'}, modes: {public: {body: '正文'}}})}),
    cacheKey: 'railway-exhibit:museum:pantograph',
  }).kind, 'cached');
})().catch((error) => {
  console.error(error);
  process.exit(1);
});
"""
    result = subprocess.run(
        ["node", "-e", script],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr
