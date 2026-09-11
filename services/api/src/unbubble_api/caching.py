"""How long a response may be reused, and by whom.

The front page ranks every published story on every request, which is around
600ms on the current corpus and grows with it. None of it is per-reader: the
pipeline publishes on a schedule, so between two runs every request produces
the same page. Saying so in a header lets Caddy, the browser and the Nuxt
server's own stale-while-revalidate window each stop asking, which is cheaper
than any cache this process could keep and cannot go stale in a way that
outlives the header.

Two headers, and the second is the one that is easy to forget. `Cache-Control`
says how long. `Vary: Accept-Language` says the answer depends on a request
header -- which it does, because a request without `?lang=` falls back to
`Accept-Language`. Without it a shared cache is free to hand a German page to
the next reader whichever language they asked for, and the bug would appear
only under a cache, only sometimes.
"""

from collections.abc import Awaitable, Callable

from starlette.requests import Request
from starlette.responses import Response

from unbubble_core.config import Settings

__all__ = ["add_cache_headers"]

#: Reference data against reader-facing content. Outlets, publishers and the
#: methodology change when the seeds do, which is a deploy; stories change when
#: the pipeline runs. Both are expressed as multiples of the pipeline cadence
#: rather than as absolute numbers, so one setting moves them together.
_REFERENCE_PREFIXES = ("/v1/outlets", "/v1/publishers", "/v1/methodology")


def _max_age(path: str, settings: Settings) -> int | None:
    """Seconds, or None for a response that must not be cached at all."""
    if not path.startswith("/v1/"):
        # Liveness and readiness answer a question about *now*. A cached
        # readiness probe is worse than no probe: it reports the health of
        # whatever the process was doing minutes ago.
        return None
    if path.startswith(_REFERENCE_PREFIXES):
        return settings.api_cache_seconds * 3
    return settings.api_cache_seconds


async def add_cache_headers(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Attach caching policy to successful reads, and to nothing else.

    Only GET, and only 200: a 404 that said "reusable for five minutes" would
    outlive the publication that fixes it, and a write must never be cached at
    all.
    """
    response = await call_next(request)
    if request.method != "GET" or response.status_code != 200:
        return response

    seconds = _max_age(request.url.path, request.app.state.settings)
    if seconds is None:
        response.headers["Cache-Control"] = "no-store"
        return response

    # `stale-while-revalidate` lets a cache serve the slightly old page while it
    # fetches the new one, which is what keeps a 600ms rebuild off the reader's
    # critical path rather than merely off most of them.
    response.headers["Cache-Control"] = (
        f"public, max-age={seconds}, stale-while-revalidate={seconds}"
    )
    response.headers.setdefault("Vary", "Accept-Language")
    return response
