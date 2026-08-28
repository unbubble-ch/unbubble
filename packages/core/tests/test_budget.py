"""The spend cap is a ceiling on surprise."""

from unbubble_core.llm.budget import over_cap


def test_cap_binds_at_or_above() -> None:
    assert over_cap(25.0, 25.0)
    assert over_cap(30.0, 25.0)
    assert not over_cap(24.99, 25.0)


def test_zero_or_negative_cap_disables_the_guard() -> None:
    """Misconfiguring the cap to 0 must not stop the pipeline dead."""
    assert not over_cap(1000.0, 0.0)
    assert not over_cap(1000.0, -1.0)
