"""One failing feed is a row in `make health`; every feed failing is an outage."""

import pytest
from dagster import Failure

from unbubble_pipeline.assets._common import fail_if_nothing_worked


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
