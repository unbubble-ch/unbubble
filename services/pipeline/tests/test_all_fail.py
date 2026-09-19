"""One failing feed is a row in `make health`; every feed failing is an outage.

The same rule one level down: one failing *item* is a dead letter, and a batch
in which every item fails is the outage.
"""

import pytest
from dagster import Failure, build_asset_context

from unbubble_pipeline.assets._common import fail_if_nothing_worked, per_item


def test_all_attempted_failed_raises() -> None:
    with pytest.raises(Failure):
        fail_if_nothing_worked(asset="rss_poll", done=0, failed=17, min_failed=1)


def test_partial_failure_is_a_degradation_not_an_outage() -> None:
    fail_if_nothing_worked(asset="rss_poll", done=1, failed=16, min_failed=1)


def test_nothing_attempted_is_not_a_failure() -> None:
    """An empty batch (no pending articles) is a quiet run, not a broken one."""
    fail_if_nothing_worked(asset="fetch_fulltext", done=0, failed=0, min_failed=1)


def test_one_bad_item_is_a_dead_letter_not_an_outage() -> None:
    # Below the minimum sample a total loss is not a Failure ...
    fail_if_nothing_worked(asset="x", done=0, failed=1)
    fail_if_nothing_worked(asset="x", done=0, failed=2)
    # ... at or above it, it is.
    with pytest.raises(Failure):
        fail_if_nothing_worked(asset="x", done=0, failed=3)


def test_a_source_poll_has_no_minimum_sample() -> None:
    """The two callers differ only in this. A model call that fails once is a
    bad item; a feed that fails is a publisher, and losing the only one we
    asked is already unambiguous."""
    with pytest.raises(Failure):
        fail_if_nothing_worked(asset="rss_poll", done=0, failed=1, min_failed=1)
    fail_if_nothing_worked(asset="extract_article", done=0, failed=1)


def test_one_poisoned_item_does_not_take_the_batch_with_it() -> None:
    """The 2026-09-19 outage, in miniature.

    A single article raised while its prompt was being built -- outside the
    guard around the model call -- and failed `classify_opinion`, which failed
    the ingest run. Because a raise stores no label, the same article came back
    in the next batch and did it again, every half hour, for eighteen hours.
    """
    context = build_asset_context()

    def work(item: int) -> str:
        if item == 3:
            raise ValueError("render(): placeholders left unfilled: ['ai']")
        return "done"

    guarded = per_item(work, context=context, asset="classify_opinion", default="failed")
    outcomes = [guarded(item) for item in range(5)]

    assert outcomes == ["done", "done", "done", "failed", "done"]
    fail_if_nothing_worked(asset="classify_opinion", done=4, failed=1)


def test_every_item_failing_is_still_an_outage() -> None:
    """The guard isolates a bad row; it does not hide a bug in the code.

    A prompt whose placeholder no caller fills raises on every item, not one,
    so the batch achieves nothing and the run goes red exactly as before.
    """
    context = build_asset_context()

    def work(item: int) -> str:
        raise ValueError("render(): placeholders left unfilled: ['target_language']")

    guarded = per_item(work, context=context, asset="synthesize", default="failed")
    outcomes = [guarded(item) for item in range(4)]

    assert outcomes == ["failed"] * 4
    with pytest.raises(Failure):
        fail_if_nothing_worked(asset="synthesize", done=0, failed=len(outcomes))
