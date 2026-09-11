from unbubble_pipeline.crawl.extract import Extraction, public_preview


def extracted(*, description=None, text=None):
    return Extraction(
        text=text,
        title="Title",
        description=description,
        published_at=None,
        author=None,
    )


def test_public_preview_combines_distinct_abstract_and_opening() -> None:
    preview = public_preview(
        extracted(description="Publisher abstract.", text="Opening paragraph.\nSecond paragraph."),
        400,
    )
    assert preview == "Publisher abstract. Opening paragraph."


def test_public_preview_does_not_repeat_an_opening_used_as_description() -> None:
    preview = public_preview(
        extracted(description="The opening.", text="The opening. More detail.\nSecond paragraph."),
        400,
    )
    assert preview == "The opening. More detail."


def test_public_preview_is_bounded_and_can_fall_back_to_opening() -> None:
    preview = public_preview(extracted(text="x" * 500), 400)
    assert preview is not None
    assert len(preview) == 400
