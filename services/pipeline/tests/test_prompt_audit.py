"""Recovering the wording behind a synthesis whose prompt file is gone.

`prompt_version` is a hash and nothing more: it does not say which commit to
look in. That is tolerable only while something can do the looking, so the
search itself is tested against a repository built here rather than against
this one's history, which would make the test a record of our own past.
"""

import hashlib
import subprocess
from pathlib import Path

from unbubble_pipeline.cli.prompts import history_digests


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", "-b", "main", str(tmp_path)], check=True)
    for key, value in (("user.email", "t@example.com"), ("user.name", "T")):
        subprocess.run(["git", "-C", str(tmp_path), "config", key, value], check=True)
    (tmp_path / "prompts").mkdir()
    return tmp_path


def _commit(repo: Path, message: str) -> str:
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", message], check=True)
    return subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()[:12]


def test_a_deleted_prompt_is_still_found_by_its_hash(tmp_path: Path) -> None:
    """The case the whole command exists for.

    Delete a prompt, and the syntheses it produced keep naming it. Nothing on
    disk answers them; the blob still does.
    """
    repo = _repo(tmp_path)
    (repo / "prompts" / "synthesis.md").write_text("first wording")
    first = _commit(repo, "add")
    (repo / "prompts" / "synthesis.md").unlink()
    _commit(repo, "delete")

    found = history_digests(repo)
    assert found[_digest("first wording")] == ("synthesis", first)


def test_one_name_can_hold_several_texts(tmp_path: Path) -> None:
    """Which is why the filename was never the version.

    `synthesis_v1.md` had six different contents over its life here. A lookup
    keyed on the name would have returned whichever one it happened to find; a
    lookup keyed on content returns the text that was actually used.
    """
    repo = _repo(tmp_path)
    prompt = repo / "prompts" / "synthesis.md"
    prompt.write_text("first wording")
    first = _commit(repo, "one")
    prompt.write_text("second wording")
    second = _commit(repo, "two")

    found = history_digests(repo)
    assert found[_digest("first wording")] == ("synthesis", first)
    assert found[_digest("second wording")] == ("synthesis", second)


def test_a_commit_is_dated_from_when_the_wording_first_appeared(tmp_path: Path) -> None:
    """Oldest, not newest.

    A prompt that sat unchanged through ten commits was written once, and the
    commit worth reporting is the one that wrote it -- the later ones say
    nothing about the wording.
    """
    repo = _repo(tmp_path)
    (repo / "prompts" / "synthesis.md").write_text("stable wording")
    first = _commit(repo, "write the prompt")
    (repo / "prompts" / "slug.md").write_text("something else")
    _commit(repo, "an unrelated prompt")

    assert history_digests(repo)[_digest("stable wording")] == ("synthesis", first)


def test_a_rename_is_not_a_new_version(tmp_path: Path) -> None:
    """Blobs are read by object id, so identical content is hashed once.

    This is exactly what the `_vN` removal did: thirteen files changed name and
    not one changed content, so every stored hash still resolves.
    """
    repo = _repo(tmp_path)
    (repo / "prompts" / "synthesis_v5.md").write_text("unchanged wording")
    first = _commit(repo, "before")
    subprocess.run(
        ["git", "-C", str(repo), "mv", "prompts/synthesis_v5.md", "prompts/synthesis.md"],
        check=True,
    )
    _commit(repo, "rename")

    found = history_digests(repo)
    assert found[_digest("unchanged wording")] == ("synthesis_v5", first)


def test_a_repository_with_no_prompt_history_is_empty_not_an_error(tmp_path: Path) -> None:
    """`git cat-file --batch` with empty input is a hang waiting to happen."""
    repo = _repo(tmp_path)
    (repo / "README.md").write_text("nothing to do with prompts")
    _commit(repo, "unrelated")

    assert history_digests(repo) == {}
