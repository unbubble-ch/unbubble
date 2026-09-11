"""Which prompt files are still load-bearing, and which can go.

A synthesis records the sha256 of the prompt that produced it, which is what
lets anyone trace published text back to the exact wording behind it. So a
prompt file may not be deleted merely because nothing imports it any more, and
`prompts/` would otherwise only ever grow.

This answers the question that makes deletion safe: for every `prompt_version`
in the database, is the text still recoverable? Run it against the database that
matters -- production, not a development snapshot -- before removing anything.

Two places count as recoverable, and the difference is the point. A digest that
matches a file on disk is one anybody can look up. A digest that matches only a
blob in git history is one somebody has to go digging for, because the hash does
not say which commit to look in -- which is what `--history` does here, once, so
that the answer can be written down instead of rediscovered.
"""

import argparse
import hashlib
import re
import subprocess
from collections import Counter
from pathlib import Path

from sqlalchemy import func, select

from unbubble_core.db import session_scope
from unbubble_core.llm.prompts import prompt_digests, unresolvable
from unbubble_core.models import Synthesis
from unbubble_core.paths import find_repo_data_root
from unbubble_pipeline.synthesis.policy import INPUT_POLICY_VERSION

__all__ = ["add_parser", "audit", "history_digests"]

#: What `load_prompt` writes into `prompt_version`: a truncated sha256. The one
#: legitimate exception is `INPUT_POLICY_VERSION`, which versions rules that live
#: in code rather than in a prompt file; anything else is a value somebody wrote
#: by hand into a column documented as a hash.
_DIGEST = re.compile(r"[0-9a-f]{16}")


def _git(*args: str, cwd: Path) -> str:
    return subprocess.run(  # noqa: S603  # fixed argv, no shell, repo-local
        ["git", *args],  # noqa: S607  # git is on PATH by construction here
        cwd=cwd,
        capture_output=True,
        check=True,
        text=True,
    ).stdout


def history_digests(repo: Path | None = None) -> dict[str, tuple[str, str]]:
    """Every prompt text ever committed, by its digest.

    Maps a digest to the filename and the oldest commit that carried that exact
    content. Oldest rather than newest because it dates the wording: a prompt
    that survived ten commits unchanged was written once.

    Blobs are read by object id, so identical content committed under two names
    -- which is what a rename is -- is hashed once.
    """
    root = repo or find_repo_data_root()
    commits = _git("rev-list", "--all", "--", "prompts", cwd=root).split()

    # Reverse chronological out of rev-list, so walking backwards reaches the
    # oldest commit first and `setdefault` keeps it.
    first_seen: dict[str, tuple[str, str]] = {}
    for commit in reversed(commits):
        listing = _git("ls-tree", "-r", commit, "--", "prompts", cwd=root)
        for line in listing.splitlines():
            meta, _, path = line.partition("\t")
            parts = meta.split()
            if len(parts) != 3 or parts[1] != "blob":
                continue
            first_seen.setdefault(parts[2], (Path(path).stem, commit[:12]))

    if not first_seen:
        return {}

    # One `cat-file` for every blob rather than one process each: the repository
    # holds a few hundred of them and the batch protocol is the documented way
    # to ask.
    batch = subprocess.run(
        ["git", "cat-file", "--batch"],  # noqa: S607
        cwd=root,
        input="\n".join(first_seen).encode(),
        capture_output=True,
        check=True,
    ).stdout

    found: dict[str, tuple[str, str]] = {}
    offset = 0
    while offset < len(batch):
        end = batch.index(b"\n", offset)
        oid, _kind, size = batch[offset:end].split()
        body = batch[end + 1 : end + 1 + int(size)]
        offset = end + 1 + int(size) + 1  # the trailing newline cat-file adds
        digest = hashlib.sha256(body).hexdigest()[:16]
        found.setdefault(digest, first_seen[oid.decode()])
    return found


def _report_inventory(files: dict[str, str], used: Counter[str], distinct: int) -> None:
    print(f"{len(files)} prompt files, {distinct} distinct versions in the database\n")

    print("referenced by stored syntheses:")
    referenced = {digest: name for digest, name in files.items() if used.get(digest)}
    for digest, name in sorted(referenced.items(), key=lambda kv: -used[kv[0]]):
        print(f"  {name:30} {used[digest]:>7} syntheses")
    if not referenced:
        print("  (none)")

    orphans = sorted(name for digest, name in files.items() if not used.get(digest))
    print("\nnot referenced by any stored synthesis:")
    for name in orphans:
        print(f"  {name}")
    if not orphans:
        print("  (none)")
    print(
        "\n  An orphan is still not automatically deletable: a prompt named in\n"
        "  code is the one the next run will use. Check both."
    )


def audit(search_history: bool = False) -> int:
    """Report which prompt files are referenced, which are orphaned, and which
    stored versions no longer resolve."""
    files = prompt_digests()

    with session_scope() as session:
        rows = session.execute(
            select(Synthesis.prompt_version, func.count()).group_by(Synthesis.prompt_version)
        ).all()

    used: Counter[str] = Counter()
    for version, count in rows:
        for part in str(version).split("+"):
            used[part] += count

    _report_inventory(files, used, len(rows))

    # The failure this command exists to catch, rather than the inventory above.
    # The current policy label is expected in that column and is not a prompt;
    # only *superseded* labels show up below, which is the right answer, since
    # those name rules that no longer exist anywhere.
    missing = unresolvable((str(version) for version, _ in rows), ignore=(INPUT_POLICY_VERSION,))
    if not missing:
        print("\nevery stored prompt version resolves to a file on disk")
        return 0

    print("\nSTORED VERSIONS THAT NO LONGER RESOLVE ON DISK:")
    if not search_history:
        for version, parts in sorted(missing.items()):
            print(f"  {version}  missing: {', '.join(parts)}")
        print("\n  Published syntheses name a prompt whose text is not on disk.")
        print("  Re-run with --history to look for it in git.")
        return 1

    history = history_digests()
    lost: list[str] = []
    mislabelled: list[str] = []
    for version, parts in sorted(missing.items()):
        print(f"  {version}")
        for part in parts:
            where = history.get(part)
            if where:
                print(f"    {part}  -> {where[0]}.md at {where[1]}")
            elif not _DIGEST.fullmatch(part):
                print(f"    {part}  -> not a digest at all")
                mislabelled.append(part)
            else:
                print(f"    {part}  -> NOT IN GIT")
                lost.append(part)

    if mislabelled:
        # Worth separating, because it is a different fault with a different
        # fix. A label in this column was never going to resolve to a file:
        # nothing hashed it, so there is no wording to find and no bug in the
        # search. Either it is a superseded `INPUT_POLICY_VERSION`, whose rules
        # live in code and are readable in git, or it is junk from a manual run.
        print(f"\n  {len(mislabelled)} value(s) are labels, not hashes: {', '.join(mislabelled)}")
        print("  Look for them in the code, not in prompts/.")
    if lost:
        print(f"\n  {len(lost)} version(s) were never committed and cannot be recovered.")
        print("  Those syntheses are untraceable; nothing here can change that.")
    if lost or mislabelled:
        return 1

    print("\n  Every unresolved version is recoverable from git at the commit above.")
    return 0


def add_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    parser = sub.add_parser(
        "prompts",
        help="which prompt files are still referenced by stored syntheses",
    )
    parser.add_argument(
        "--history",
        action="store_true",
        help="hash git blobs to locate versions no longer on disk",
    )
    parser.set_defaults(handler=lambda args: audit(search_history=args.history))
