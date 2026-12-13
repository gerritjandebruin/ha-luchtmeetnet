"""Sensors for Luchtmeetnet stations."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_utc_time_change
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .api import ForecastValue, Station
from .const import ATTRIBUTION, DOMAIN
from .coordinator import (
    LuchtmeetnetConfigEntry,
    LuchtmeetnetCoordinator,
    LuchtmeetnetForecastCoordinator,
)
from .descriptions import (
    FORECAST_DESCRIPTIONS,
    ForecastSensorEntityDescription,
    description_for,
)

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LuchtmeetnetConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up one sensor per component measured at the station."""
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        LuchtmeetnetSensor(coordinator, formula)
        for formula in sorted(coordinator.components)
    ]
    if (forecast := coordinator.forecast) is not None:
        entities.extend(
            LuchtmeetnetForecastSensor(forecast, coordinator.station, description)
            for description in FORECAST_DESCRIPTIONS
        )
    async_add_entities(entities)


def _device_info(station: Station) -> DeviceInfo:
    return DeviceInfo(
        identifiers={(DOMAIN, station.number)},
        name=station.location,
        manufacturer=station.organisation or "Luchtmeetnet",
        model=station.number,
        entry_type=DeviceEntryType.SERVICE,
    )


def upcoming_hours(values: list[ForecastValue], now: datetime) -> list[ForecastValue]:
    """Return the forecast values after ``now``, oldest first."""
    return [v for v in values if v.time > now]


class LuchtmeetnetSensor(CoordinatorEntity[LuchtmeetnetCoordinator], SensorEntity):
    """Latest hourly value of one component."""

    _attr_attribution = ATTRIBUTION
    _attr_has_entity_name = True

    def __init__(self, coordinator: LuchtmeetnetCoordinator, formula: str) -> None:
        super().__init__(coordinator)
        station = coordinator.station
        self.formula = formula
        self.entity_description = description_for(formula)
        self._attr_unique_id = f"{station.number}_{formula}"
        self._attr_device_info = _device_info(station)

    @property
    def available(self) -> bool:
        return super().available and self.formula in self.coordinator.data

    @property
    def native_value(self) -> float | None:
        if (m := self.coordinator.data.get(self.formula)) is None:
            return None
        return m.value

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if (m := self.coordinator.data.get(self.formula)) is None:
            return None
        start: datetime = m.start
        return {"measured_from": start, "measured_until": start + timedelta(hours=1)}


class LuchtmeetnetForecastSensor(
    CoordinatorEntity[LuchtmeetnetForecastCoordinator], SensorEntity
):
    """A value derived from the LKI forecast at the station location."""

    entity_description: ForecastSensorEntityDescription
    _attr_attribution = ATTRIBUTION
    _attr_has_entity_name = True
    # The hourly list changes with every model run; keep it out of the recorder.
    _unrecorded_attributes = frozenset({"forecast"})

    def __init__(
        self,
        coordinator: LuchtmeetnetForecastCoordinator,
        station: Station,
        description: ForecastSensorEntityDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{station.number}_{description.key}"
        self._attr_device_info = _device_info(station)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        # The upcoming hours shift every hour, also between two fetches.
        self.async_on_remove(
            async_track_utc_time_change(
                self.hass, self._async_hour_changed, minute=0, second=5
            )
        )

    @callback
    def _async_hour_changed(self, _now: datetime) -> None:
        self.async_write_ha_state()

    def _upcoming(self) -> list[ForecastValue]:
        return upcoming_hours(self.coordinator.data or [], dt_util.utcnow())

    @property
    def available(self) -> bool:
        return super().available and bool(self._upcoming())

    @property
    def native_value(self) -> float | datetime | None:
        return self.entity_description.value_fn(self._upcoming())

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.key != "lki_forecast":
            return None
        return {
            "forecast": [
                {"datetime": v.time.isoformat(), "value": v.value}
                for v in self._upcoming()
            ]
        }
