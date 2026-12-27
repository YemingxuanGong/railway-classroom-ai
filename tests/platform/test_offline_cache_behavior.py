import json
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app


ROOT = Path(__file__).resolve().parents[2]


def _run_node(script: str) -> None:
    result = subprocess.run(
        ["node", "-e", script],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr


def test_offline_cache_policy_is_network_first_and_never_caches_qa():
    script = r"""
const assert = require('node:assert/strict');
const cache = require('./public/offline-cache.js');
assert.equal(cache.isCacheablePublicData('/api/public/exhibits/demo/pantograph'), true);
assert.equal(cache.isCacheablePublicData('/api/public/tasks/activity-1'), true);
assert.equal(cache.isCacheablePublicData('/api/public/ask'), false);
assert.equal(cache.isCacheablePublicData('/api/public/feedback'), false);
assert.equal(cache.isCacheablePublicData('/api/staff/orgs/demo/stats'), false);
assert.equal(cache.shellForPath('/exhibit/demo/pantograph'), '/exhibit.html');
assert.equal(cache.shellForPath('/task/activity-1'), '/task.html');
assert.equal(cache.shellForPath('/admin'), null);
assert.deepEqual(cache.classifyDataFetch({responseStatus: 200, responseOk: true}), {action: 'cache-and-return'});
assert.deepEqual(cache.classifyDataFetch({responseStatus: 404}), {action: 'delete-cache'});
assert.deepEqual(cache.classifyDataFetch({responseStatus: 500}), {action: 'return-response'});
assert.deepEqual(cache.classifyDataFetch({networkFailure: true, cacheHit: true}), {action: 'use-cache'});
assert.deepEqual(cache.classifyDataFetch({networkFailure: true, cacheHit: false}), {action: 'network-error'});
assert.equal(cache.classifyDataFetch({responseOk: true, isJson: false}).action, 'return-response');
assert.match(cache.exhibitVersionLabel({content_version: 3}, true), /离线缓存/);
assert.match(cache.exhibitVersionLabel({content_version: 3}, true), /v3/);
assert.match(cache.taskVersionLabel({version_number: 2}, false), /在线已核对/);
const values = new Map();
const storage = {
  getItem: (key) => values.get(key) ?? null,
  setItem: (key, value) => values.set(key, value),
  removeItem: (key) => values.delete(key),
};
assert.equal(cache.writeStoredJson(storage, 'task', {version_number: 2}), true);
assert.equal(cache.readStoredJson(storage, 'task').version_number, 2);
cache.removeStoredValue(storage, 'task');
assert.equal(values.has('task'), false);
"""
    _run_node(script)


def test_service_worker_replaces_versions_clears_404_and_falls_back_only_offline():
    script = r"""
const assert = require('node:assert/strict');
const policy = require('./public/offline-cache.js');
const sw = require('./public/sw.js');

(async () => {

class MemoryCache {
  constructor(store, origin) {
    this.store = store;
    this.origin = origin;
  }
  key(request) {
    if (typeof request === 'string') return new URL(request, this.origin).pathname;
    return new URL(request.url).pathname;
  }
  async match(request) {
    const value = this.store.get(this.key(request));
    return value ? value.clone() : undefined;
  }
  async put(request, response) {
    this.store.set(this.key(request), response.clone());
  }
  async delete(request) {
    return this.store.delete(this.key(request));
  }
  async addAll(urls) {
    urls.forEach((url) => this.store.set(url, new Response(`precache:${url}`, {status: 200})));
  }
}

const origin = 'https://museum.example';
const stores = new Map();
const caches = {
  async open(name) {
    if (!stores.has(name)) stores.set(name, new Map());
    return new MemoryCache(stores.get(name), origin);
  },
  async keys() { return [...stores.keys()]; },
  async delete(name) { return stores.delete(name); },
};

const jsonResponse = (payload, status = 200) => new Response(JSON.stringify(payload), {
  status,
  headers: {'content-type': 'application/json; charset=utf-8'},
});

let version = 1;
let fetchImpl = async () => jsonResponse({content_version: version, modes: {public: {body: `正文 ${version}`}}});
const fetchProxy = (...args) => fetchImpl(...args);
const worker = sw.createServiceWorker({cacheStorage: caches, fetchImpl: fetchProxy, origin});
await worker.install();
const staticStore = stores.get(policy.STATIC_CACHE);
for (const path of policy.PRECACHE_URLS) assert.equal(staticStore.has(path), true);

const exhibitRequest = new Request(`${origin}/api/public/exhibits/demo/pantograph`);
let response = await worker.handleRequest(exhibitRequest);
assert.equal((await response.json()).content_version, 1);

version = 2;
response = await worker.handleRequest(exhibitRequest);
assert.equal((await response.json()).content_version, 2);
const dataStore = stores.get(policy.DATA_CACHE);
const storedResponse = dataStore.get('/api/public/exhibits/demo/pantograph');
assert.equal(JSON.parse(await storedResponse.clone().text()).content_version, 2);

fetchImpl = async () => { throw new TypeError('offline'); };
response = await worker.handleRequest(exhibitRequest);
assert.equal(response.headers.get('X-Railway-Cache'), 'offline');
assert.equal((await response.json()).content_version, 2);

fetchImpl = async () => jsonResponse({detail: 'withdrawn'}, 404);
response = await worker.handleRequest(exhibitRequest);
assert.equal(response.status, 404);
assert.equal(dataStore.has('/api/public/exhibits/demo/pantograph'), false);

staticStore.set('/exhibit.html', new Response('<main>离线讲解外壳</main>', {
  status: 200,
  headers: {'content-type': 'text/html; charset=utf-8'},
}));
fetchImpl = async () => { throw new TypeError('offline'); };
response = await worker.handleRequest({method: 'GET', url: `${origin}/exhibit/demo/pantograph`, mode: 'navigate'});
assert.equal(await response.text(), '<main>离线讲解外壳</main>');

let askFetches = 0;
fetchImpl = async () => {
  askFetches += 1;
  return jsonResponse({status: 'answered', answer: '不应缓存'});
};
const askRequest = new Request(`${origin}/api/public/ask`, {
  method: 'POST',
  headers: {'content-type': 'application/json'},
  body: JSON.stringify({question: '受电弓是什么？'}),
});
await worker.handleRequest(askRequest);
assert.equal(askFetches, 1);
assert.equal(dataStore.has('/api/public/ask'), false);

stores.set('railway-public-static-old', new Map());
await worker.activate();
assert.equal(stores.has('railway-public-static-old'), false);
assert.equal(stores.has(policy.STATIC_CACHE), true);
assert.equal(stores.has(policy.DATA_CACHE), true);
})().catch((error) => {
  console.error(error);
  process.exit(1);
});
"""
    _run_node(script)


def test_service_worker_assets_and_manifest_are_served():
    client = TestClient(app)
    sw = client.get("/sw.js")
    manifest = client.get("/manifest.webmanifest")
    icon = client.get("/app-icon.svg")
    offline_script = client.get("/offline-cache.js")

    assert sw.status_code == 200
    assert sw.headers["cache-control"] == "no-cache"
    assert sw.headers["service-worker-allowed"] == "/"
    assert "/api/public/ask" not in sw.text
    assert "/api/public/feedback" not in sw.text
    assert "LLM_API_KEY" not in sw.text
    assert manifest.status_code == 200
    assert manifest.headers["content-type"].startswith("application/manifest+json")
    manifest_payload = json.loads(manifest.text)
    assert manifest_payload["lang"] == "zh-CN"
    assert manifest_payload["display"] == "standalone"
    assert manifest_payload["icons"][0]["src"] == "/app-icon.svg"
    assert icon.status_code == 200
    assert icon.headers["content-type"].startswith("image/svg+xml")
    assert offline_script.status_code == 200

    for path in (
        "/exhibit.html",
        "/task.html",
        "/exhibit.css",
        "/exhibit.js",
        "/exhibit-cache.js",
        "/offline-cache.js",
        "/task.css",
        "/task.js",
        "/manifest.webmanifest",
        "/app-icon.svg",
    ):
        assert client.get(path).status_code == 200, path
