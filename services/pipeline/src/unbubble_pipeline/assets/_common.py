"""Guards every asset shares.

Small enough to inline and important enough not to: the rule below is the one
that turns an invisible outage red, and two copies of it drift.
"""

from dagster import Failure

#: A total loss on fewer attempts than this is a bad item, not a broken
#: provider. On 2026-08-28 a run with exactly one pending article met a model
#: that returned an empty body twice; "all 1 calls failed" read as an outage,
#: the step retried, failed again, and the whole lane went red over one dead
#: letter. Sources that fail one at a time -- a feed, a fetch -- pass 1, because
#: there the unit is a publisher and losing every publisher is unambiguous.
MIN_FAILED_FOR_OUTAGE = 3


def fail_if_nothing_worked(
    *, asset: str, done: int, failed: int, min_failed: int = MIN_FAILED_FOR_OUTAGE
) -> None:
    """Raise when a batch was attempted and every single item failed.

    This is the lesson of 2026-08-21/22, when an absent credential made every
    model call fail for over a day while the asset reported success: it had
    genuinely processed its batch, and `done == 0` was just a number in the
    metadata that nobody was reading. A run that achieves nothing must be red,
    because the Dagster UI is the only thing watching until error tracking is
    wired up (docs/project-status.md 10 (open item 6)).

    The ingestion half has the same shape and the same history: a poll in which
    every request failed -- DNS down, egress blocked, a crawler suddenly banned
    -- returned Output(0) and went green. The per-item `continue` is right for
    one bad feed and wrong for all of them.

    Deliberately not a failure rate. Some failures are normal -- one broken feed
    is a row in `make health`, one article the model will not produce valid JSON
    for is a dead letter -- so only "attempted work, achieved none" is treated
    as broken. An empty batch is a quiet run, not an outage.
    """
    if done == 0 and failed >= min_failed:
        raise Failure(
            description=(
                f"{asset}: all {failed} attempts failed and nothing was produced. "
                "Everything failing at once is an outage rather than a bad batch -- "
                "check the credential, the provider and the rate limit before re-running."
            ),
            metadata={"attempted": done + failed, "succeeded": done},
        )


__all__ = ["MIN_FAILED_FOR_OUTAGE", "fail_if_nothing_worked"]
