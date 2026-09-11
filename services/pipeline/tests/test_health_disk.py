"""Free disk is the resource a pipeline exhausts silently over weeks; health must
say so before a write fails inside a run."""

from __future__ import annotations

from collections import namedtuple

from unbubble_pipeline import health

Usage = namedtuple("Usage", "total used free")
GIB = 1024**3


def _run(monkeypatch, total: int, free: int) -> list[str]:
    monkeypatch.setattr(health.shutil, "disk_usage", lambda _path: Usage(total, total - free, free))
    return health._disk()


def test_ample_space_is_no_problem(monkeypatch) -> None:
    assert _run(monkeypatch, total=100 * GIB, free=40 * GIB) == []


def test_low_share_is_a_problem(monkeypatch) -> None:
    problems = _run(monkeypatch, total=100 * GIB, free=6 * GIB)
    assert len(problems) == 1
    assert "6%" in problems[0]


def test_low_absolute_is_a_problem_even_on_a_big_disk(monkeypatch) -> None:
    problems = _run(monkeypatch, total=2000 * GIB, free=4 * GIB)
    assert len(problems) == 1
    assert "4.0 GiB" in problems[0]
