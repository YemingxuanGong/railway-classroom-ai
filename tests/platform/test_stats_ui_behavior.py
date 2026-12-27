import json
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "public" / "stats-ui.js"
BEHAVIOR_SCRIPT = ROOT / "tests" / "platform" / "stats_ui_behavior.js"


def run_node(expression: str):
    completed = subprocess.run(
        [
            "node",
            "-e",
            f"const ui = require({json.dumps(str(SCRIPT))}); {expression}",
        ],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return completed.stdout.strip()


def run_behavior_scenario(scenario: str):
    completed = subprocess.run(
        ["node", str(BEHAVIOR_SCRIPT), scenario],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert completed.stdout.strip() == f"{scenario}: ok"


def test_stats_ui_builds_default_and_custom_date_paths():
    output = run_node(
        "console.log(JSON.stringify([ui.buildStatsPath('hunan-demo', '', ''), "
        "ui.buildStatsPath('hunan-demo', '2026-12-01', '2026-12-31')]))"
    )
    assert json.loads(output) == [
        "/api/staff/orgs/hunan-demo/stats",
        "/api/staff/orgs/hunan-demo/stats?start_date=2026-12-01&end_date=2026-12-31",
    ]


def test_stats_ui_permission_gate_prevents_editor_and_visitor_loads():
    output = run_node(
        "console.log(JSON.stringify(['owner','teacher','reviewer','editor','visitor']"
        ".map(role => [role, ui.shouldLoadStats(role, 'demo', false)])))"
    )
    assert json.loads(output) == [
        ["owner", True],
        ["teacher", True],
        ["reviewer", True],
        ["editor", False],
        ["visitor", False],
    ]


def test_stats_ui_builds_numeric_cards_and_safe_exhibit_rows():
    stats = {
        "totals": {"exhibit_visits": 12, "task_page_opens": 3},
        "mode_usage": {"public": 7},
        "feedback_types": {"helpful": 2},
        "publication": {"published": 1, "pending_review": 0},
        "exhibits": [
            {
                "title": "<img src=x onerror=alert(1)>",
                "exhibition_title": "展馆",
                "zone_title": "展区",
                "visits": 5,
                "modes": {"public": 2, "student": 1, "advanced": 1, "teacher": 1},
            }
        ],
    }
    output = run_node(
        f"const vm = ui.buildStatsViewModel({json.dumps(stats, ensure_ascii=False)}); "
        "console.log(JSON.stringify(vm))"
    )
    view = json.loads(output)
    assert view["totals"][0] == ["展项访问量", 12]
    assert view["exhibits"][0]["title"] == stats["exhibits"][0]["title"]
    assert view["exhibits"][0]["visits"] == 5
    assert "completion" not in json.dumps(view, ensure_ascii=False)


def test_stats_controller_default_load_renders_aggregate_view():
    run_behavior_scenario("default_load")


def test_stats_controller_custom_date_submit_sends_query_and_status():
    run_behavior_scenario("custom_date_submit")


def test_stats_controller_renders_untrusted_text_without_inner_html():
    run_behavior_scenario("safe_rendering")


def test_stats_controller_blocks_editor_and_visitor_requests():
    run_behavior_scenario("permission_gate")
