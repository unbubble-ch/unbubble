"""Guards every asset shares.

Small enough to inline and important enough not to: the rule below is the one
that turns an invisible outage red, and two copies of it drift.
"""

from collections.abc import Callable

from dagster import AssetExecutionContext, Failure

from unbubble_core.config import get_settings
from unbubble_core.spend import over_cap, spend_today, unpriced_today
from unbubble_pipeline.resources import PostgresResource

#: One spelling of the reason across every LLM asset. An operator reading a
#: run's metadata after a quiet hour should see the same phrase whichever
#: asset stopped, not several that have to be recognised separately.
CAP_REACHED = "daily spend cap reached"


def budget_left(
    context: AssetExecutionContext, db: PostgresResource, max_usd: float | None
) -> bool:
    """False, with the reason logged, when today's spend has hit its ceiling."""
    settings = get_settings()
    cap = settings.llm_daily_spend_cap_usd
    if max_usd is not None:
        cap = min(cap, max_usd)
    with db.session() as session:
        unpriced = unpriced_today(session)
        spent = spend_today(session)
    if unpriced:
        context.log.error(
            "%d successful model calls today have no price; skipping batch so the spend cap "
            "cannot be bypassed",
            unpriced,
        )
        return False
    if over_cap(spent, cap):
        context.log.warning("spend cap reached: USD %.2f of %.2f today; skipping batch", spent, cap)
        return False
    return True


#: A total loss on fewer attempts than this is a bad item, not a broken
#: provider. On 2026-08-28 a run with exactly one pending article met a model
#: that returned an empty body twice; "all 1 calls failed" read as an outage,
#: the step retried, failed again, and the whole lane went red over one dead
#: letter. Sources that fail one at a time -- a feed, a fetch -- pass 1, because
#: there the unit is a publisher and losing every publisher is unambiguous.
MIN_FAILED_FOR_OUTAGE = 3


def per_item[I, T](
    work: Callable[[I], T], *, context: AssetExecutionContext, asset: str, default: T
) -> Callable[[I], T]:
    """Wrap one item's work so that item's failure is not the run's.

    The batch assets each had a per-item function whose body was assumed not to
    raise: the model call was guarded, everything around it was not. Building
    the prompt sits outside that guard, and on 2026-09-19 a headline carrying
    the real event name "Swiss {ai} Weeks" raised there, killed `classify_opinion`,
    and -- because an article that raises stores no label -- came back in the
    next batch half an hour later and did it again. Eighteen hours of no
    ingestion, and therefore no new stories, out of one article.

    Loudness is unaffected, because it was never per item that reported an
    outage. A fault in the code rather than in one item hits every item, and
    `fail_if_nothing_worked` still raises on a batch that achieved nothing;
    what stops is a single bad row deciding for the rest. The ingestion assets
    have worked this way per feed and per fetch all along, and triage already
    does it for one story whose release is not ready -- this is that rule said
    once instead of five times.
    """

    def guarded(item: I) -> T:
        try:
            return work(item)
        # Logged with a traceback and the item's id, counted as that item's
        # failure, and still red through `fail_if_nothing_worked` when every
        # item does it -- which is the approval this blind catch needs.
        except Exception:
            context.log.exception("%s: %r failed; the rest of the batch continues", asset, item)
            return default

    return guarded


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


__all__ = ["MIN_FAILED_FOR_OUTAGE", "fail_if_nothing_worked", "per_item"]
