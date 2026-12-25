import json
from pathlib import Path

from app.corpus import load_corpus
from app.retrieval import RetrievalEngine


EVALUATION_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "evaluation" / "retrieval-questions.json"
)


def test_answerable_evaluation_questions_rank_expected_evidence() -> None:
    cases = json.loads(EVALUATION_PATH.read_text(encoding="utf-8"))["answerable"]
    engine = RetrievalEngine(load_corpus().passages)

    hits = 0
    for case in cases:
        outcome = engine.search(case["question"], top_k=3)
        returned_ids = [result.passage.id for result in outcome.results]
        hits += case["expected_chunk_id"] in returned_ids

    assert hits / len(cases) >= 0.8


def test_unanswerable_evaluation_questions_are_rejected() -> None:
    cases = json.loads(EVALUATION_PATH.read_text(encoding="utf-8"))["unanswerable"]
    engine = RetrievalEngine(load_corpus().passages)

    failures = [
        case["question"]
        for case in cases
        if engine.search(case["question"]).has_evidence
    ]
    assert failures == []
