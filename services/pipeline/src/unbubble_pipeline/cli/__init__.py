"""One console script for every operator command: ``unbubble-pipeline``.

The Makefile used to be the CLI, and the commands behind it had grown eighteen
``__main__`` blocks of which three used argparse. That is fine until someone
needs to know what exists: there was no way to ask. A single entry point with a
subcommand tree makes `--help` the answer, and it puts the parsing in one place
instead of in each script's own reading of `sys.argv`.

Every `python -m unbubble_pipeline.X` path still works, because the Makefile,
`docker-compose.yml` and the deploy scripts invoke them and a refactor must not
require a redeploy to stay operable. Those modules now delegate here rather
than parse for themselves, so there is one implementation of each command and
two ways to reach it.

argparse rather than a dependency: it is in the standard library, three of
these commands already used it, and nothing here needs more than subcommands
and flags.
"""

import argparse
import sys
from collections.abc import Callable, Sequence

from unbubble_pipeline.cli import prompts as prompts_cli
from unbubble_pipeline.cli import review as review_cli


def _delegate(run: Callable[[], int], prog: str, argv: Sequence[str]) -> int:
    """Run a script that reads `sys.argv` itself, with the arguments given here.

    Used only for the seed and backfill scripts, whose parsing lives in the
    script. Swapping the argument vector keeps one implementation rather than
    a second parser here that could drift from the one the script enforces.
    """
    saved = sys.argv
    sys.argv = [prog, *argv]
    try:
        return run()
    finally:
        sys.argv = saved


def _health(_args: argparse.Namespace) -> int:
    from unbubble_pipeline import health

    return health.main()


def _status(_args: argparse.Namespace) -> int:
    from unbubble_pipeline import status

    return status.main()


def _stories(args: argparse.Namespace) -> int:
    from unbubble_pipeline import stories

    return stories.show(only_cross=args.cross, show_rejects=args.rejected)


def _quality(args: argparse.Namespace) -> int:
    from unbubble_pipeline import quality

    return quality.report(days=args.days)


def _prune(args: argparse.Namespace) -> int:
    from unbubble_pipeline import prune

    if args.slug is None:
        return prune.survey()
    return prune.prune(args.slug, args.apply)


def _ops(rest: Sequence[str]) -> int:
    from unbubble_pipeline import ops

    return ops.main(list(rest))


def _backfill(args: argparse.Namespace) -> int:
    from unbubble_pipeline import backfill_previews, backfill_public_previews

    if args.what == "previews":
        return _delegate(backfill_previews.main, "backfill-previews", args.rest)
    return _delegate(backfill_public_previews.main, "backfill-public-previews", args.rest)


def _seeds(args: argparse.Namespace) -> int:
    from unbubble_pipeline import wikidata, wikidata_diff, zefix_diff

    runners = {
        "wikidata": (wikidata.main, "seeds-wikidata"),
        "wikidata-diff": (wikidata_diff.main, "seeds-wikidata-diff"),
        "zefix-diff": (zefix_diff.main, "seeds-zefix-diff"),
    }
    run, prog = runners[args.what]
    return _delegate(run, prog, args.rest)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="unbubble-pipeline",
        description="Operator commands for the unbubble.ch pipeline.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("health", help="is the pipeline running and inside its budget").set_defaults(
        handler=_health
    )
    sub.add_parser("status", help="is ingestion delivering, and how deep").set_defaults(
        handler=_status
    )

    review_cli.add_parser(sub)

    stories = sub.add_parser("stories", help="eyeball what clustering produced")
    stories.add_argument("--cross", action="store_true", help="cross-language stories only")
    stories.add_argument("--rejected", action="store_true", help="also clusters below the gate")
    stories.set_defaults(handler=_stories)

    quality = sub.add_parser("quality", help="the weekly quality report")
    quality.add_argument("--days", type=int, default=7)
    quality.set_defaults(handler=_quality)

    prune = sub.add_parser("prune", help="drop members a re-clustering no longer agrees with")
    prune.add_argument("slug", nargs="?", help="omit to survey every story")
    prune.add_argument("--apply", action="store_true", help="without this it is a dry run")
    prune.set_defaults(handler=_prune)

    # The run-queue commands keep their own parser: it is the one the deploy
    # scripts already call, and a second copy here could accept an argument the
    # real one rejects.
    # Listed so it shows up in `--help`; the arguments never reach this parser
    # (see `main`), because the one that knows them lives in `ops`.
    sub.add_parser(
        "ops",
        help="Dagster run queue: queue, cancel-in-flight, fail-zombies, backfill, ...",
        add_help=False,
    ).add_argument("rest", nargs=argparse.REMAINDER)

    backfill = sub.add_parser("backfill", help="one-off crawls for material ingestion missed")
    backfill.add_argument("what", choices=("previews", "public-previews"))
    backfill.add_argument("rest", nargs=argparse.REMAINDER)
    backfill.set_defaults(handler=_backfill)

    prompts_cli.add_parser(sub)

    seeds = sub.add_parser("seeds", help="refresh or check the seed reference data")
    seeds.add_argument("what", choices=("wikidata", "wikidata-diff", "zefix-diff"))
    seeds.add_argument("rest", nargs=argparse.REMAINDER)
    seeds.set_defaults(handler=_seeds)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    words = list(sys.argv[1:] if argv is None else argv)
    # `ops` is handed over whole, before this parser looks at it. Its own
    # parser is the one the deploy scripts already call, and a second copy here
    # could accept a flag the real one rejects -- but argparse resolves a
    # leading `--flag` against the outer parser before a REMAINDER can claim
    # it, so `ops --help` would be answered by the wrong parser.
    if words and words[0] == "ops":
        return _ops(words[1:])
    args = build_parser().parse_args(words)
    handler: Callable[[argparse.Namespace], int] = args.handler
    return handler(args)


if __name__ == "__main__":
    raise SystemExit(main())
