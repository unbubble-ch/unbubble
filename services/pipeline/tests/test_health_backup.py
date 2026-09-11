"""A nightly backup that stopped succeeding must page an operator."""

from datetime import UTC, datetime, timedelta

from unbubble_core.config import Settings
from unbubble_pipeline import health


def test_missing_backup_marker_is_a_problem(monkeypatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
    settings = Settings(backup_success_path=str(tmp_path / "missing"))
    monkeypatch.setattr(health, "get_settings", lambda: settings)
    assert health._backup(datetime.now(UTC)) == ["no verified off-site backup has succeeded"]


def test_recent_backup_is_healthy(monkeypatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
    marker = tmp_path / "latest-success"
    marker.touch()
    settings = Settings(backup_success_path=str(marker), backup_max_age_hours=26)
    monkeypatch.setattr(health, "get_settings", lambda: settings)
    assert health._backup(datetime.now(UTC)) == []


def test_stale_backup_is_a_problem(monkeypatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
    marker = tmp_path / "latest-success"
    marker.touch()
    now = datetime.now(UTC) + timedelta(hours=27)
    settings = Settings(backup_success_path=str(marker), backup_max_age_hours=26)
    monkeypatch.setattr(health, "get_settings", lambda: settings)
    assert health._backup(now) == ["last verified off-site backup is 27.0h old"]


def test_an_unreadable_marker_is_a_problem_not_a_crash(monkeypatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
    """Taken from production, 2026-09-11.

    The deploy wrote its first success marker into a directory the container's
    user cannot traverse. `stat` raised PermissionError, which nothing caught,
    so the whole check died on question four of nine -- and Telegram carried a
    stack trace for hours while Stage 1 was failing 58% of its calls unseen
    behind it. A monitor is worth having only if every branch of it returns.
    """
    marker = tmp_path / "vault" / "latest-success"
    marker.parent.mkdir()
    marker.touch()
    marker.parent.chmod(0o000)
    settings = Settings(backup_success_path=str(marker))
    monkeypatch.setattr(health, "get_settings", lambda: settings)
    try:
        problems = health._backup(datetime.now(UTC))
    finally:
        # Restored before tmp_path cleanup, which cannot remove it otherwise.
        marker.parent.chmod(0o755)

    assert len(problems) == 1
    assert "cannot read" in problems[0]


def test_unknown_freshness_is_not_reported_as_no_backup(monkeypatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
    """The two point an investigation at opposite halves of the system.

    "No verified off-site backup has succeeded" sends someone to the backup
    job; an unreadable marker sends them to filesystem permissions. Collapsing
    them into one message would send every investigation to the wrong place
    half the time.
    """
    marker = tmp_path / "vault" / "latest-success"
    marker.parent.mkdir()
    marker.touch()
    marker.parent.chmod(0o000)
    settings = Settings(backup_success_path=str(marker))
    monkeypatch.setattr(health, "get_settings", lambda: settings)
    try:
        unreadable = health._backup(datetime.now(UTC))
    finally:
        marker.parent.chmod(0o755)

    settings = Settings(backup_success_path=str(tmp_path / "absent"))
    monkeypatch.setattr(health, "get_settings", lambda: settings)
    assert health._backup(datetime.now(UTC)) != unreadable
