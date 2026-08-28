"""One failing feed is a row in `make health`; every feed failing is an outage."""

import pytest
from dagster import Failure

from unbubble_pipeline.assets.ingestion import _fail_if_every_source_failed


def test_all_attempted_failed_raises() -> None:
    with pytest.raises(Failure):
        _fail_if_every_source_failed(asset="rss_poll", attempted=17, failed=17)


def test_partial_failure_is_a_degradation_not_an_outage() -> None:
    _fail_if_every_source_failed(asset="rss_poll", attempted=17, failed=16)


def test_nothing_attempted_is_not_a_failure() -> None:
    """An empty batch (no pending articles) is a quiet run, not a broken one."""
    _fail_if_every_source_failed(asset="fetch_fulltext", attempted=0, failed=0)


def test_one_bad_item_is_a_dead_letter_not_an_outage() -> None:
    from unbubble_pipeline.assets.synthesis import _fail_if_nothing_worked

    # Below the minimum sample a total loss is not a Failure ...
    _fail_if_nothing_worked(asset="x", done=0, failed=1)
    _fail_if_nothing_worked(asset="x", done=0, failed=2)
    # ... at or above it, it is.
    import pytest
    from dagster import Failure

    with pytest.raises(Failure):
        _fail_if_nothing_worked(asset="x", done=0, failed=3)
