"""Integracja SunIntegrator – dane falowników z API sunintegratora."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .const import DOMAIN
from .coordinator import SunConfigEntry, SunIntegratorCoordinator

PLATFORMS = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: SunConfigEntry) -> bool:
    coordinator = SunIntegratorCoordinator(hass, entry)
    # Jeśli plik jest niedostępny przy starcie, HA sam ponowi próbę (ConfigEntryNotReady).
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    info = coordinator.data["info"]
    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, coordinator.gateway_id)},
        manufacturer="SunIntegrator",
        name=f"SunIntegrator {info.get('pvsno', '')}".strip(),
        model=info.get("hst"),
        sw_version=info.get("pvver"),
        serial_number=info.get("pvsno"),
        configuration_url=f"http://{info['myip']}" if info.get("myip") else None,
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: SunConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: SunConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
