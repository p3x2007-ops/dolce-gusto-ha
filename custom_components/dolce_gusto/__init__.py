"""Dolce Gusto integration for Home Assistant."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN

PLATFORMS: list[str] = ["sensor", "binary_sensor"]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the Dolce Gusto component (webhook + services)."""
    hass.data.setdefault(DOMAIN, {})

    async def handle_webhook(hass: HomeAssistant, webhook_id: str, request) -> None:
        """Receive data push from external scraper."""
        import json

        body = await request.read()
        data = json.loads(body)
        hass.data[DOMAIN]["last_data"] = data
        hass.bus.async_fire(f"{DOMAIN}_data_updated", data)

    from homeassistant.components.webhook import async_register

    async_register(hass, DOMAIN, "Dolce Gusto Data Push",
                   f"{DOMAIN}_data_push", handle_webhook)

    async def handle_update_cookie(call: ServiceCall) -> None:
        """Store cookie from login script."""
        hass.data[DOMAIN]["cookie"] = call.data.get("cookie", "")

    async def handle_refresh(call: ServiceCall) -> None:
        """Trigger a data refresh event."""
        hass.bus.async_fire(f"{DOMAIN}_refresh_requested")

    hass.services.async_register(DOMAIN, "update_cookie", handle_update_cookie)
    hass.services.async_register(DOMAIN, "refresh", handle_refresh)

    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Dolce Gusto from a config entry."""
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {
        "email": entry.data["email"],
        "password": entry.data["password"],
        "capsolver_key": entry.data.get("capsolver_key", ""),
    }

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok
