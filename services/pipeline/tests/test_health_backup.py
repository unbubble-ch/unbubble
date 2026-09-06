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
