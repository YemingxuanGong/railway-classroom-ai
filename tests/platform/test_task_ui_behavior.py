import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_task_ui_builds_selection_payload_and_runs_lifecycle():
    script = r"""
const assert = require('node:assert/strict');
const ui = require('./public/task-ui.js');
const payload = ui.buildCreatePayload({
  title: '机车动力研学', instructions: '观察并记录', ageRange: '小学高年级至初中',
  expiresAt: '2027-01-31T15:59', exhibits: [{
    id: 'ex-1', checked: true, taskText: '观察机车的能量来源',
    questions: [{ text: '机车怎样获得动力？', checked: true }, { text: '未选择', checked: false }],
  }],
});
assert.deepEqual(payload.items, [{ exhibit_id: 'ex-1', task_text: '观察机车的能量来源', selected_questions: ['机车怎样获得动力？'] }]);
let sheet = ui.reduceTaskAction({ state: 'draft', active_version_id: null, expires_at: null, versions: [] }, 'create', payload);
assert.equal(ui.mode(sheet, new Date('2026-12-26T00:00:00Z')), 'draft');
assert.deepEqual(ui.actionsFor('draft'), ['publish']);
sheet = ui.reduceTaskAction(sheet, 'publish', { versionId: sheet.versions[0].id });
assert.equal(ui.mode(sheet, new Date('2026-12-26T00:00:00Z')), 'active');
sheet = ui.reduceTaskAction(sheet, 'withdraw', {});
assert.equal(ui.mode(sheet, new Date('2026-12-26T00:00:00Z')), 'withdrawn');
assert.deepEqual(ui.actionsFor('withdrawn'), ['revise']);
assert.deepEqual(ui.actionsFor('active'), ['preview', 'copy', 'qr', 'withdraw']);
const revision = ui.revisionPayload(sheet);
assert.equal(revision.items[0].exhibit_id, 'ex-1');
sheet = ui.reduceTaskAction(sheet, 'revise', revision);
assert.equal(ui.mode(sheet, new Date('2026-12-26T00:00:00Z')), 'draft');
assert.equal(sheet.versions.length, 2);
assert.deepEqual(ui.actionsFor(ui.mode(sheet, new Date('2026-12-26T00:00:00Z'))), ['publish']);
"""
    result = subprocess.run(["node", "-e", script], cwd=ROOT, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr


def test_expired_task_offers_revision_not_preview_or_publish():
    script = r"""
const assert = require('node:assert/strict');
const ui = require('./public/task-ui.js');
const now = new Date('2026-12-26T00:00:00Z');
const sheet = { state: 'active', active_version_id: 'v1', expires_at: '2026-01-01T00:00:00Z', versions: [
  { id: 'v1', version_number: 1, state: 'published', title: '任务', instructions: '', age_range: '全年龄', expires_at: '2026-01-01T00:00:00Z', items: [] },
] };
assert.equal(ui.mode(sheet, now), 'expired');
assert.deepEqual(ui.actionsFor('expired'), ['revise']);
const revision = ui.revisionPayload(sheet, now);
assert.equal(revision.expires_at, null);
const revised = ui.reduceTaskAction(sheet, 'revise', revision);
assert.equal(ui.mode(revised, now), 'draft');
assert.deepEqual(ui.actionsFor(ui.mode(revised, now)), ['publish']);
const published = ui.reduceTaskAction(revised, 'publish', { versionId: revised.versions.at(-1).id });
assert.equal(ui.mode(published, now), 'active');
assert.equal(published.active_version_id, revised.versions.at(-1).id);
"""
    result = subprocess.run(["node", "-e", script], cwd=ROOT, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr


def test_expired_draft_offers_recovery_revision_without_past_expiry():
    script = r"""
const assert = require('node:assert/strict');
const ui = require('./public/task-ui.js');
const now = new Date('2026-12-26T00:00:00Z');
const sheet = {
  state: 'draft', active_version_id: null, expires_at: null,
  versions: [{
    id: 'v1', version_number: 1, state: 'draft', title: '过期草稿', instructions: '',
    age_range: '全年龄', expires_at: '2026-01-01T00:00:00Z',
    items: [{ exhibit_id: 'ex-1', task_text: '观察机车', suggested_questions: [] }],
  }],
};
assert.equal(ui.mode(sheet, now), 'expired');
assert.deepEqual(ui.actionsFor(ui.mode(sheet, now)), ['revise']);
const revision = ui.revisionPayload(sheet, now);
assert.equal(revision.expires_at, null);
const revised = ui.reduceTaskAction(sheet, 'revise', revision);
assert.equal(ui.mode(revised, now), 'draft');
assert.equal(revised.versions.at(-1).expires_at, null);
"""
    result = subprocess.run(["node", "-e", script], cwd=ROOT, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
