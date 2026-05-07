"""Binary sensor platform for Dolce Gusto."""
from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up Dolce Gusto binary sensors from a config entry."""
    async_add_entities(
        [
            DolceGustoConnectedSensor(hass, entry),
            DolceGustoDescalingSensor(hass, entry),
        ],
        True,
    )


class DolceGustoBaseBinarySensor(BinarySensorEntity):
    """Base class for Dolce Gusto binary sensors."""

    _attr_has_entity_name = True

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._entry = entry
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": "Dolce Gusto",
            "manufacturer": "Nescafé",
        }

    @property
    def _data(self) -> dict:
        return self.hass.data.get(DOMAIN, {}).get("last_data", {})

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            self.hass.bus.async_listen(
                f"{DOMAIN}_data_updated", self._handle_update
            )
        )

    @callback
    def _handle_update(self, event: Event) -> None:
        self.async_write_ha_state()


class DolceGustoConnectedSensor(DolceGustoBaseBinarySensor):
    """Machine connected binary sensor."""

    _attr_name = "Connected"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    @property
    def unique_id(self) -> str:
        return f"{self._entry.entry_id}_connected"

    @property
    def is_on(self) -> bool | None:
        state = self._data.get("state")
        if state is None:
            return None
        return state == "connected"


class DolceGustoDescalingSensor(DolceGustoBaseBinarySensor):
    """Descaling needed binary sensor."""

    _attr_name = "Descaling Needed"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    @property
    def unique_id(self) -> str:
        return f"{self._entry.entry_id}_descaling_needed"

    @property
    def is_on(self) -> bool | None:
        info = self._data.get("machine_info", {})
        if not info:
            return None
        return info.get("descaling_required", False) or info.get("descaling_needed", False)
