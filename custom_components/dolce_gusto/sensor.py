"""Sensor platform for Dolce Gusto."""
from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up Dolce Gusto sensors from a config entry."""
    async_add_entities(
        [
            DolceGustoAccountSensor(hass, entry),
            DolceGustoLoyaltyPointsSensor(hass, entry),
            DolceGustoLastOrderSensor(hass, entry),
            DolceGustoBeveragesSensor(hass, entry),
            DolceGustoMachineSensor(hass, entry),
        ],
        True,
    )


class DolceGustoBaseSensor(SensorEntity):
    """Base class for Dolce Gusto sensors."""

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
        """Register event listener."""
        self.async_on_remove(
            self.hass.bus.async_listen(
                f"{DOMAIN}_data_updated", self._handle_update
            )
        )

    @callback
    def _handle_update(self, event: Event) -> None:
        self.async_write_ha_state()


class DolceGustoAccountSensor(DolceGustoBaseSensor):
    """Account connection status sensor."""

    _attr_name = "Account"
    _attr_icon = "mdi:account-check"

    @property
    def unique_id(self) -> str:
        return f"{self._entry.entry_id}_account"

    @property
    def native_value(self) -> str:
        return self._data.get("state", "unknown")

    @property
    def extra_state_attributes(self) -> dict:
        return {"customer_name": self._data.get("customer_name", "")}


class DolceGustoLoyaltyPointsSensor(DolceGustoBaseSensor):
    """Loyalty points sensor."""

    _attr_name = "Loyalty Points"
    _attr_icon = "mdi:star-circle"
    _attr_native_unit_of_measurement = "points"

    @property
    def unique_id(self) -> str:
        return f"{self._entry.entry_id}_loyalty_points"

    @property
    def native_value(self) -> int | None:
        return self._data.get("loyalty_points")


class DolceGustoLastOrderSensor(DolceGustoBaseSensor):
    """Last order sensor."""

    _attr_name = "Last Order"
    _attr_icon = "mdi:package-variant-closed"

    @property
    def unique_id(self) -> str:
        return f"{self._entry.entry_id}_last_order"

    @property
    def native_value(self) -> str | None:
        orders = self._data.get("orders", [])
        if orders:
            o = orders[0]
            return f"{o.get('date', '')} — {o.get('total', '')}"
        return None

    @property
    def extra_state_attributes(self) -> dict:
        orders = self._data.get("orders", [])
        return {"orders": orders[:5]} if orders else {}


class DolceGustoBeveragesSensor(DolceGustoBaseSensor):
    """Beverage stats sensor."""

    _attr_name = "Beverages"
    _attr_icon = "mdi:coffee"
    _attr_native_unit_of_measurement = "boissons"

    @property
    def unique_id(self) -> str:
        return f"{self._entry.entry_id}_beverages"

    @property
    def native_value(self) -> int | None:
        stats = self._data.get("beverage_stats", {})
        return stats.get("total")

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "stats": self._data.get("beverage_stats", {}),
            "history": self._data.get("beverage_history", [])[:10],
        }


class DolceGustoMachineSensor(DolceGustoBaseSensor):
    """Machine info sensor."""

    _attr_name = "Machine"
    _attr_icon = "mdi:coffee-maker"

    @property
    def unique_id(self) -> str:
        return f"{self._entry.entry_id}_machine"

    @property
    def native_value(self) -> str | None:
        info = self._data.get("machine_info", {})
        return info.get("name") or info.get("model_name") or None

    @property
    def extra_state_attributes(self) -> dict:
        return self._data.get("machine_info", {})
