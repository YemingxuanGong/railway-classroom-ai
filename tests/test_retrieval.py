import pytest

from app.corpus import load_corpus
from app.retrieval import RetrievalEngine


@pytest.fixture(scope="module")
def engine() -> RetrievalEngine:
    return RetrievalEngine(load_corpus().passages)


@pytest.mark.parametrize(
    ("question", "expected_chunk_id"),
    [
        ("我国标准轨距是多少毫米？", "railway-basics-01"),
        ("蒸汽机车和电力机车分别靠什么提供动力？", "locomotive-basics-01"),
        ("铁路客运服务链包含哪些环节？", "station-services-01"),
        ("唐胥铁路什么时候开通，有什么历史意义？", "railway-history-01"),
        ("在站台候车时应该注意什么？", "station-safety-01"),
        ("可以在铁路上行走或者停下来拍照吗？", "station-safety-02"),
    ],
)
def test_relevant_question_returns_expected_passage(
    engine: RetrievalEngine,
    question: str,
    expected_chunk_id: str,
) -> None:
    outcome = engine.search(question)

    assert outcome.has_evidence is True
    assert expected_chunk_id in [result.passage.id for result in outcome.results]
    assert outcome.results[0].passage.id == expected_chunk_id


@pytest.mark.parametrize(
    "question",
    [
        "明天北京到上海还有余票吗？",
        "告诉我某趟列车的实时位置",
        "铁路内部调度口令是什么？",
        "附近有什么好吃的餐厅？",
    ],
)
def test_out_of_scope_question_fails_evidence_gate(
    engine: RetrievalEngine,
    question: str,
) -> None:
    outcome = engine.search(question)

    assert outcome.has_evidence is False
    assert outcome.results == ()


def test_results_are_sorted_by_score_and_limited_by_top_k(engine: RetrievalEngine) -> None:
    outcome = engine.search("铁路安全和乘车注意事项", top_k=2)

    assert len(outcome.results) <= 2
    scores = [result.score for result in outcome.results]
    assert scores == sorted(scores, reverse=True)
    assert all(result.matched_terms for result in outcome.results)


def test_question_without_searchable_terms_is_insufficient(engine: RetrievalEngine) -> None:
    outcome = engine.search("什么？")

    assert outcome.has_evidence is False
    assert outcome.results == ()
