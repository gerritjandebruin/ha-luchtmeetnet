"""Tests for the LKI forecast."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any, Self

from custom_components.luchtmeetnet.api import ForecastValue, LuchtmeetnetClient
from custom_components.luchtmeetnet.descriptions import FORECAST_DESCRIPTIONS
from custom_components.luchtmeetnet.sensor import upcoming_hours

T0 = datetime(2026, 12, 13, 13, tzinfo=UTC)


class _Response:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.status = 200
        self._payload = payload

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def json(self, **_kwargs: object) -> dict[str, Any]:
        return self._payload


class _Session:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def get(self, url: str, params: dict[str, Any], **_kwargs: object) -> _Response:
        self.calls.append((url, params))
        return _Response(self.payload)


def _row(hours: int, value: float | None) -> dict[str, Any]:
    return {
        "formula": "LKI",
        "value": value,
        "timestamp_measured": (T0 + timedelta(hours=hours)).isoformat(),
    }


def _values(*pairs: tuple[int, float]) -> list[ForecastValue]:
    return [ForecastValue(T0 + timedelta(hours=h), v) for h, v in pairs]


def _value(key: str, upcoming: list[ForecastValue]) -> float | datetime | None:
    description = next(d for d in FORECAST_DESCRIPTIONS if d.key == key)
    return description.value_fn(upcoming)


def test_get_forecast_parses_sorts_and_skips_missing() -> None:
    """Rows are sorted, rounded and rows without a value are dropped."""
    session = _Session(
        {"data": [_row(2, 3.5), _row(0, 4.519999980926514), _row(1, None)]}
    )
    client = LuchtmeetnetClient(session)  # type: ignore[arg-type]

    values = asyncio.run(client.async_get_forecast("LKI", 52.1, 5.1))

    assert values == _values((0, 4.52), (2, 3.5))
    url, params = session.calls[0]
    assert url.endswith("/concentrations")
    assert params == {
        "formula": "lki",
        "latitude": "52.100000",
        "longitude": "5.100000",
    }


def test_get_forecast_outside_coverage_is_empty() -> None:
    """Outside the Netherlands the API returns an empty list."""
    client = LuchtmeetnetClient(_Session({"data": []}))  # type: ignore[arg-type]
    assert asyncio.run(client.async_get_forecast("LKI", 48.0, 2.0)) == []


def test_upcoming_hours_drops_past_and_current_timestamps() -> None:
    """Only hours after now count; an old stray value is ignored too."""
    values = [
        ForecastValue(T0 - timedelta(days=20), 9.0),
        *_values((0, 4.0), (1, 5.0), (2, 3.0)),
    ]
    now = T0 + timedelta(minutes=43)
    assert upcoming_hours(values, now) == _values((1, 5.0), (2, 3.0))


def test_forecast_sensor_values() -> None:
    """Next hour, maximum and the earliest hour with the lowest index."""
    upcoming = _values((1, 5.0), (2, 3.0), (3, 7.5), (4, 3.0))
    assert _value("lki_forecast", upcoming) == 5.0
    assert _value("lki_forecast_max", upcoming) == 7.5
    assert _value("lki_forecast_best_time", upcoming) == T0 + timedelta(hours=2)


def test_forecast_sensor_values_without_data() -> None:
    """All values are None when there are no upcoming hours."""
    for description in FORECAST_DESCRIPTIONS:
        assert description.value_fn([]) is None
