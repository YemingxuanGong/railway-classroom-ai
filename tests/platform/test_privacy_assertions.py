from app.main import app  # noqa: F401 - 触发所有 ORM 模型注册
from app.platform.db import Base


TASK_TABLES = (
    "task_sheets",
    "task_sheet_versions",
    "task_sheet_items",
    "task_open_counters",
)
STATS_TABLES = (
    "exhibit_usage_counters",
    "feedback_type_daily_counters",
    "usage_counters",
    "monthly_usage_counters",
    "platform_monthly_usage",
)
TASK_FORBIDDEN_TOKENS = (
    "student_name",
    "student_id",
    "student_account",
    "student_answer",
    "answer",
    "score",
    "grade",
    "completion",
    "email",
    "account",
    "ip_address",
    "raw_ip",
)
STATS_FORBIDDEN_TOKENS = TASK_FORBIDDEN_TOKENS + (
    "question",
    "comment",
    "user",
    "session",
    "device",
    "browser",
)


def _column_names(table_name: str) -> list[str]:
    return [column.name.lower() for column in Base.metadata.tables[table_name].columns]


def test_task_tables_contain_no_student_answers_grades_or_identity_columns():
    for table_name in TASK_TABLES:
        for column_name in _column_names(table_name):
            for token in TASK_FORBIDDEN_TOKENS:
                assert token not in column_name, f"{table_name}.{column_name}"


def test_anonymous_stats_tables_contain_only_aggregate_non_identity_columns():
    for table_name in STATS_TABLES:
        for column_name in _column_names(table_name):
            for token in STATS_FORBIDDEN_TOKENS:
                assert token not in column_name, f"{table_name}.{column_name}"
