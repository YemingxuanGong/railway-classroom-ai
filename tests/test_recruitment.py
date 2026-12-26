from dataclasses import dataclass

import pytest

from app.corpus import load_corpus
from app.qa import QAService
from app.retrieval import RetrievalEngine


@dataclass
class FakeModel:
    def complete(self, *, system_prompt: str, user_prompt: str) -> str:
        return '{"can_answer":true,"answer":"该公告列出了多个铁路相关专业[E1]。","citation_ids":["E1"]}'


@pytest.fixture(scope="module")
def corpus():
    return load_corpus()


@pytest.fixture(scope="module")
def recruitment_passages(corpus):
    return [passage for passage in corpus.passages if passage.category == "招聘专业"]


def test_recruitment_records_cover_multiple_years_bureaus_and_degrees(
    corpus,
    recruitment_passages,
) -> None:
    assert len(recruitment_passages) >= 7
    assert {passage.document_title[:4] for passage in recruitment_passages} >= {"2026", "2027"}
    bureaus = {
        corpus.sources[passage.source_ids[0]].publisher
        for passage in recruitment_passages
    }
    assert len(bureaus) >= 6
    assert any("本科" in passage.title for passage in recruitment_passages)
    assert any("专科" in passage.title or "高职" in passage.title for passage in recruitment_passages)


def test_every_recruitment_record_links_to_official_recruitment_platform(corpus) -> None:
    recruitment_passages = [
        passage for passage in corpus.passages if passage.category == "招聘专业"
    ]

    assert all(
        corpus.sources[passage.source_ids[0]].url.startswith(
            "https://rczp.china-railway.com.cn/"
        )
        for passage in recruitment_passages
    )


@pytest.mark.parametrize(
    ("question", "expected_id"),
    [
        (
            "2027年南宁局本科及以上招聘公告涉及哪些专业？",
            "recruitment:2027-nanning-undergraduate",
        ),
        (
            "2027年北京局大专学历招聘专业有哪些？",
            "recruitment:2027-beijing-vocational",
        ),
        (
            "2027年南昌局高职招聘专业有哪些？",
            "recruitment:2027-nanchang-vocational",
        ),
        (
            "2027年乌鲁木齐局本科招聘涉及哪些专业？",
            "recruitment:2027-urumqi-undergraduate",
        ),
        (
            "2026年哈尔滨局本科招聘岗位专业有哪些？",
            "recruitment:2026-harbin-undergraduate",
        ),
        (
            "青藏集团2027年本科招聘专业有哪些？",
            "recruitment:2027-qinghai-tibet-undergraduate",
        ),
    ],
)
def test_recruitment_question_retrieves_matching_announcement(
    corpus,
    question: str,
    expected_id: str,
) -> None:
    outcome = RetrievalEngine(corpus.passages).search(question, top_k=3)

    assert outcome.has_evidence is True
    assert expected_id in [result.passage.id for result in outcome.results]


@pytest.mark.parametrize(
    "question",
    [
        "2027年南宁局现在还能报名吗？",
        "2027年北京局录用名单在哪里？",
        "2027年各铁路局分别招聘哪些专业？",
    ],
)
def test_current_status_and_incomplete_aggregate_questions_are_rejected(
    corpus,
    question: str,
) -> None:
    engine = RetrievalEngine(corpus.passages)

    outcome = engine.search(question)

    assert outcome.has_evidence is False


def test_recruitment_answer_gets_official_announcement_warning(corpus) -> None:
    question = "2027年南昌局高职招聘专业有哪些？"
    evidence = RetrievalEngine(corpus.passages).search(question).results

    result = QAService(FakeModel()).answer(question, evidence)

    assert result.status == "answered"
    assert "官方原公告岗位表为准" in result.answer
