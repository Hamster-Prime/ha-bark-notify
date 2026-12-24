"""The Bark integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.loader import async_get_integration

from .bark_api import BarkClient
from .const import (
    CONF_DEVICE_KEY,
    CONF_ENCRYPTION,
    CONF_ENCRYPTION_KEY,
    CONF_SERVER_URL,
    DATA_CLIENTS,
    DATA_RUNTIME,
    DATA_VERSION,
    DOMAIN,
    PLATFORMS,
    RUNTIME_STATUS,
    RUNTIME_TIME,
    STATUS_UNKNOWN,
)
from .service import async_setup_services


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up a Bark config entry."""
    client = BarkClient(
        server_url=entry.data[CONF_SERVER_URL],
        device_key=entry.data[CONF_DEVICE_KEY],
        encryption=entry.data.get(CONF_ENCRYPTION, "none"),
        encryption_key=entry.data.get(CONF_ENCRYPTION_KEY),
        session=async_get_clientsession(hass),
    )
    domain_data = hass.data.setdefault(DOMAIN, {})
    # Reuse the manifest version loaded by HA's own loader (no disk I/O
    # in the event loop) so DeviceInfo.sw_version stays in sync.
    if DATA_VERSION not in domain_data:
        integration = await async_get_integration(hass, DOMAIN)
        # DeviceInfo.sw_version must be a plain str (an AwesomeVersion
        # instance breaks device registry comparisons against None).
        domain_data[DATA_VERSION] = str(integration.version)
    clients = domain_data.setdefault(DATA_CLIENTS, {})
    clients[entry.entry_id] = client
    domain_data.setdefault(DATA_RUNTIME, {})[entry.entry_id] = {
        RUNTIME_STATUS: STATUS_UNKNOWN,
        RUNTIME_TIME: None,
    }

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await async_setup_services(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a Bark config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    clients = hass.data.get(DOMAIN, {}).get(DATA_CLIENTS, {})
    client: BarkClient | None = clients.pop(entry.entry_id, None)
    if client is not None:
        await client.async_close()
    runtime = hass.data.get(DOMAIN, {}).get(DATA_RUNTIME, {})
    runtime.pop(entry.entry_id, None)
    return unload_ok
