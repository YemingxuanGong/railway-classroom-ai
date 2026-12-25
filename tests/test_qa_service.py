from dataclasses import dataclass, field

from app.corpus import load_corpus
from app.qa import QAService
from app.retrieval import RetrievalEngine


@dataclass
class FakeModel:
    response: str
    calls: list[dict[str, str]] = field(default_factory=list)

    def complete(self, *, system_prompt: str, user_prompt: str) -> str:
        self.calls.append(
            {"system_prompt": system_prompt, "user_prompt": user_prompt}
        )
        return self.response


def retrieved_evidence(question: str = "我国标准轨距是多少毫米？"):
    engine = RetrievalEngine(load_corpus().passages)
    return engine.search(question).results


def test_valid_answer_and_evidence_citation_are_accepted() -> None:
    model = FakeModel(
        '{"can_answer":true,"answer":"我国铁路采用的标准轨距是 1435 毫米[E1]。","citation_ids":["E1"]}'
    )
    result = QAService(model).answer(
        "我国标准轨距是多少毫米？",
        retrieved_evidence(),
    )

    assert result.status == "answered"
    assert result.answer.endswith("[E1]。")
    assert result.citation_ids == ("E1",)
    assert len(model.calls) == 1
    assert "标准轨距" in model.calls[0]["user_prompt"]


def test_unknown_citation_is_rejected_and_answer_is_hidden() -> None:
    model = FakeModel(
        '{"can_answer":true,"answer":"这是未经核验的回答[E9]。","citation_ids":["E9"]}'
    )
    result = QAService(model).answer("标准轨距是多少？", retrieved_evidence())

    assert result.status == "unverified"
    assert result.answer is None
    assert result.citation_ids == ()


def test_answer_must_contain_the_same_evidence_tags_as_citation_list() -> None:
    model = FakeModel(
        '{"can_answer":true,"answer":"我国铁路采用标准轨距。","citation_ids":["E1"]}'
    )
    result = QAService(model).answer("标准轨距是多少？", retrieved_evidence())

    assert result.status == "unverified"
    assert result.answer is None


def test_model_can_decline_when_evidence_does_not_answer_question() -> None:
    model = FakeModel(
        '{"can_answer":false,"answer":"","citation_ids":[]}'
    )
    result = QAService(model).answer(
        "这条资料能否说明所有机车的最高速度？",
        retrieved_evidence(),
    )

    assert result.status == "insufficient_evidence"
    assert result.answer is None


def test_non_json_model_output_is_marked_unverified() -> None:
    model = FakeModel("模型没有按要求返回 JSON")
    result = QAService(model).answer("标准轨距是多少？", retrieved_evidence())

    assert result.status == "unverified"
    assert result.answer is None
