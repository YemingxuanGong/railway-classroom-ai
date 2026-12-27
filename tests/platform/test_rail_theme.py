from __future__ import annotations

import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app


ROOT = Path(__file__).resolve().parents[2]
client = TestClient(app)


def test_all_public_pages_load_shared_railway_theme() -> None:
    expected = {
        "/": "rail-home",
        "/admin": "rail-admin",
        "/exhibit/hunan-demo/pantograph-traction": "rail-exhibit",
        "/task/example": "rail-task",
        "/privacy": "rail-privacy",
    }
    for path, page_class in expected.items():
        response = client.get(path)
        assert response.status_code == 200
        assert '<link rel="stylesheet" href="/rail-theme.css" />' in response.text
        assert f'class="rail-page {page_class}"' in response.text


def test_homepage_contains_original_railway_illustration_and_brand_mark() -> None:
    page = client.get("/").text

    assert 'src="/rail-hero.svg"' in page
    assert 'src="/app-icon.svg"' in page
    assert "V1 正式版 · 已上线" in page
    assert "第三阶段" not in page


def test_rail_theme_defines_track_ticket_and_responsive_contracts() -> None:
    response = client.get("/rail-theme.css")

    assert response.status_code == 200
    assert "text/css" in response.headers["content-type"]
    css = response.text
    required_selectors = (
        "body.rail-page::before",
        ".rail-hero-art",
        "body.rail-home .rail-gallery-grid",
        "body.rail-home .rail-photo::after",
        "body.rail-exhibit .exhibit-photo::after",
        'url("/images/rail-night-platform.jpg")',
        "body.rail-home .topic-card::before",
        "body.rail-home .document-panel::before",
        "body.rail-exhibit .mode-switcher::before",
        "body.rail-task .task-shell::before",
        "body.rail-task .task-item::before",
        "body.rail-admin .shell > header::after",
        "body.rail-privacy .privacy-hero",
        "@media (max-width: 680px)",
        "@media (prefers-reduced-motion: reduce)",
    )
    for selector in required_selectors:
        assert selector in css
    assert "linear-gradient" in css
    assert "repeating-linear-gradient" in css
    assert "@import" not in css


def test_railway_svg_assets_are_served_and_use_natural_palette() -> None:
    hero = client.get("/rail-hero.svg")
    icon = client.get("/app-icon.svg")

    assert hero.status_code == 200
    assert "image/svg+xml" in hero.headers["content-type"]
    assert icon.status_code == 200
    for color in ("#365654", "#c56837", "#f5f1e8"):
        assert color in hero.text
        assert color in icon.text
    assert "M96 222" in hero.text
    assert "M178 410" in icon.text


def test_offline_precache_includes_shared_theme_and_illustration() -> None:
    script = r"""
const assert = require('node:assert/strict');
const cache = require('./public/offline-cache.js');
assert.equal(cache.CACHE_VERSION, '20261229-3');
assert.equal(cache.PRECACHE_URLS.includes('/rail-theme.css'), true);
assert.equal(cache.PRECACHE_URLS.includes('/rail-hero.svg'), true);
assert.equal(cache.PRECACHE_URLS.includes('/images/rail-landscape.jpg'), true);
assert.equal(cache.PRECACHE_URLS.includes('/images/rail-night-closeup.jpg'), true);
assert.equal(cache.PRECACHE_URLS.includes('/images/rail-night-platform.jpg'), true);
"""
    result = subprocess.run(
        ["node", "-e", script],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr


def test_railway_photos_are_served_and_used_on_public_pages() -> None:
    for path in (
        "/images/rail-landscape.jpg",
        "/images/rail-night-closeup.jpg",
        "/images/rail-night-platform.jpg",
    ):
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/jpeg"
        assert len(response.content) > 30_000

    home = client.get("/").text
    exhibit = client.get("/exhibit/hunan-demo/bogie-stability").text
    assert "/images/rail-landscape.jpg" in home
    assert "/images/rail-night-platform.jpg" in home
    assert "/images/rail-night-closeup.jpg" in exhibit
