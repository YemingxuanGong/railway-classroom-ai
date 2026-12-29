import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.platform.content_service import validate_suggested_questions
from app.retrieval import tokenize


def _version(public_body: str, student_body: str = "", public_questions=None):
    return SimpleNamespace(
        id="version-quality",
        exhibit_id="exhibit-quality",
        sources=[],
        body_json={
            "public": {
                "title": "受电弓与轨道知识",
                "body": public_body,
                "suggested_questions": public_questions or [],
            },
            "student": {
                "title": "受电弓与轨道知识",
                "body": student_body,
                "suggested_questions": [],
            },
            "advanced": {"title": "", "body": "", "suggested_questions": []},
            "teacher": {"title": "", "body": "", "suggested_questions": []},
        },
    )


def test_railway_dictionary_preserves_domain_terms_used_by_questions():
    assert "受电弓" in tokenize("受电弓装在哪里？")
    assert "道砟" in tokenize("道砟只是普通石头吗？")
    assert "制动盘" in tokenize("为什么制动盘会发热？")
    assert "机车" in tokenize("火车头为什么能拉动列车？")


def test_answerable_recommended_questions_pass_validation():
    version = _version(
        "受电弓安装在电力机车或电动车组车顶，向上接触接触网取得电能。轨道由钢轨、轨枕、扣件和道砟组成。",
        public_questions=["受电弓装在哪里？", "道砟只是普通石头吗？"],
    )

    validate_suggested_questions(version)


def test_recommended_question_may_use_another_mode_of_same_exhibit():
    version = _version(
        "机车把电能转换成牵引动力。",
        student_body="受电弓安装在电力机车车顶，负责从接触网取得电流。",
        public_questions=["受电弓装在哪里？"],
    )

    validate_suggested_questions(version)


def test_unanswerable_recommended_question_blocks_submission():
    version = _version(
        "我国标准轨距为1435毫米。",
        public_questions=["明天成都到大理的余票是多少？"],
    )

    with pytest.raises(ValueError, match="无法从本展项的已填写正文中检索到证据"):
        validate_suggested_questions(version)


def test_all_current_v1_recommended_questions_have_same_exhibit_evidence():
    root = Path(__file__).resolve().parents[2]
    exhibits = json.loads(
        (root / "data" / "exhibition_v1" / "exhibits.json").read_text(encoding="utf-8")
    )["exhibits"]

    for exhibit in exhibits:
        version = SimpleNamespace(
            id=exhibit["slug"],
            exhibit_id=exhibit["slug"],
            sources=[],
            body_json=exhibit["modes"],
        )
        validate_suggested_questions(version)
