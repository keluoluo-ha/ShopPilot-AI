"""Tool handlers must coerce ISO date strings before hitting asyncpg."""

from datetime import date

from backend.tools.handlers import _as_date


def test_as_date_parses_iso_string() -> None:
    assert _as_date("2026-11-01") == date(2026, 11, 1)


def test_as_date_passes_real_date_through() -> None:
    value = date(2026, 11, 30)
    assert _as_date(value) is value


def test_as_date_ignores_time_suffix() -> None:
    assert _as_date("2026-11-01T00:00:00") == date(2026, 11, 1)
