from app.corpus import load_corpus


def test_corpus_contains_project_categories_and_source_metadata() -> None:
    corpus = load_corpus()

    categories = {passage.category for passage in corpus.passages}
    assert {"机车", "车站", "铁路历史", "安全知识"} <= categories
    assert len(corpus.passages) >= 20
    assert all(passage.source_ids for passage in corpus.passages)
    assert all(
        source_id in corpus.sources
        for passage in corpus.passages
        for source_id in passage.source_ids
    )


def test_markdown_sections_become_separate_passages() -> None:
    corpus = load_corpus()

    safety_passages = [
        passage for passage in corpus.passages if passage.document_id == "station-safety"
    ]
    assert len(safety_passages) == 2
    assert all(passage.text and passage.title for passage in safety_passages)
