from __future__ import annotations

import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app


ROOT = Path(__file__).resolve().parents[2]
client = TestClient(app)


def test_privacy_page_covers_anonymous_data_model_retention_and_model_terms() -> None:
    response = client.get("/privacy")

    assert response.status_code == 200
    text = response.text
    required_phrases = (
        "免注册",
        "不收集姓名、手机号、学校和班级",
        "不收集学生答案和成绩",
        "聚合统计",
        "教师自助注册时主动提交邮箱和密码",
        "不可逆哈希",
        "不保存尝试输入的邀请码、密码或原始 IP",
        "24 小时",
        "90 天",
        "Cookie",
        "IndexedDB",
        "Service Worker",
        "DeepSeek",
        "训练",
        "美国俄勒冈",
        "不用于广告画像",
        "异常数据",
        "不提供完整离线问答",
        "https://cdn.deepseek.com/policies/zh-CN/deepseek-open-platform-privacy-policy.html",
        "https://github.com/YemingxuanGong/railway-classroom-ai/issues",
    )
    for phrase in required_phrases:
        assert phrase in text
    assert "googletagmanager" not in text
    assert "<script" not in text
    assert "<form" not in text


def test_privacy_static_assets_and_explicit_links_are_served() -> None:
    assert client.get("/privacy.html").status_code == 200
    privacy_css = client.get("/privacy.css")
    assert privacy_css.status_code == 200
    assert "text/css" in privacy_css.headers["content-type"]

    for path in ("/", "/exhibit/hunan-demo/pantograph", "/task/example"):
        page = client.get(path)
        assert page.status_code == 200
        assert 'href="/privacy"' in page.text


def test_privacy_page_is_available_in_static_offline_precache() -> None:
    script = r"""
const assert = require('node:assert/strict');
const cache = require('./public/offline-cache.js');
assert.equal(cache.shellForPath('/privacy'), '/privacy.html');
assert.equal(cache.shellForPath('/privacy.html'), '/privacy.html');
assert.equal(cache.shellForPath('/admin'), null);
assert.equal(cache.PRECACHE_URLS.includes('/privacy.html'), true);
assert.equal(cache.PRECACHE_URLS.includes('/privacy.css'), true);
assert.equal(cache.CACHE_VERSION, '20261229-3');
"""
    result = subprocess.run(
        ["node", "-e", script],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr
