from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[2]


def test_online_404_clears_cache_and_never_returns_withdrawn_content():
    script = """
const assert = require('node:assert/strict');
const cache = require('./public/exhibit-cache.js');
const values = new Map([['railway-exhibit:org:old', JSON.stringify({exhibit: {title: '已撤回内容'}})]]);
const storage = {
  getItem: (key) => values.get(key) ?? null,
  removeItem: (key) => values.delete(key),
};
const result = cache.classifyLoadFailure({
  responseStatus: 404,
  online: true,
  networkFailure: false,
  storage,
  cacheKey: 'railway-exhibit:org:old',
});
assert.equal(result.kind, 'unpublished');
assert.equal(result.data, null);
assert.equal(values.has('railway-exhibit:org:old'), false);
"""
    result = subprocess.run(
        ["node", "-e", script], cwd=ROOT, text=True, encoding="utf-8", errors="replace", capture_output=True
    )
    assert result.returncode == 0, result.stderr


def test_only_network_failure_uses_cached_content():
    script = """
const assert = require('node:assert/strict');
const cache = require('./public/exhibit-cache.js');
const data = {exhibit: {title: '已审核缓存'}, modes: {public: {body: '正文'}}};
const values = new Map([['key', JSON.stringify(data)]]);
const storage = {getItem: (key) => values.get(key) ?? null, removeItem: (key) => values.delete(key)};
assert.equal(cache.classifyLoadFailure({responseStatus: null, online: false,
  networkFailure: true, storage, cacheKey: 'key'}).kind, 'cached');
assert.equal(cache.classifyLoadFailure({responseStatus: 500, online: true,
  networkFailure: false, storage, cacheKey: 'key'}).kind, 'error');
"""
    result = subprocess.run(
        ["node", "-e", script], cwd=ROOT, text=True, encoding="utf-8", errors="replace", capture_output=True
    )
    assert result.returncode == 0, result.stderr
