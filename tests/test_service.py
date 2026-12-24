"""Tests for the bark.send service."""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er, device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.bark.bark_api import BarkAuthError, BarkPayload
from custom_components.bark.const import (
    CONF_DEVICE_KEY,
    CONF_NAME,
    CONF_SERVER_URL,
    DATA_CLIENTS,
    DOMAIN,
)
from custom_components.bark.service import SERVICE_SCHEMA, build_payload


def _mock_entry(unique="TESTKEY"):
    return MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_NAME: "iPhone",
            CONF_SERVER_URL: "https://api.day.app",
            CONF_DEVICE_KEY: unique,
        },
        unique_id=unique,
    )


def test_build_payload_basic():
    payload = build_payload({"message": "hi", "title": "t"})
    assert payload.title == "t"
    assert payload.body == "hi"


def test_build_payload_markdown_overrides_message():
    payload = build_payload({"message": "hi", "markdown": "# md"})
    assert payload.body is None
    assert payload.markdown == "# md"


def test_build_payload_all_fields():
    payload = build_payload(
        {
            "message": "b",
            "title": "t",
            "subtitle": "st",
            "markdown": "",
            "level": "critical",
            "volume": 9,
            "badge": 2,
            "call": True,
            "auto_copy": True,
            "copy": "c",
            "sound": "minuet",
            "icon": "https://e/i",
            "image": "https://e/img",
            "group": "g",
            "is_archive": True,
            "ttl": 30,
            "url": "https://e",
            "action": "alert",
            "id": "id1",
            "delete": False,
        }
    )
    assert payload.level == "critical" and payload.volume == 9
    assert payload.call is True
    assert payload.auto_copy is True
    assert payload.is_archive is True


async def _setup_entry(hass: HomeAssistant, enable_custom_integrations):
    entry = _mock_entry()
    entry.add_to_hass(hass)
    with patch(
        "custom_components.bark.config_flow.BarkClient.push",
        new=AsyncMock(return_value=None),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


async def test_service_send_calls_client_push(
    hass: HomeAssistant, enable_custom_integrations
):
    entry = await _setup_entry(hass, enable_custom_integrations)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    button_entity_id = registry.async_get_entity_id(
        "button", DOMAIN, f"{entry.entry_id}_test_push"
    )
    assert button_entity_id is not None
    client = hass.data[DOMAIN][DATA_CLIENTS][entry.entry_id]
    with patch.object(client, "push", new=AsyncMock()) as pushed:
        await hass.services.async_call(
            DOMAIN,
            "send",
            {"message": "hello", "entity_id": button_entity_id},
            blocking=True,
        )
    pushed.assert_awaited_once()
    sent_payload: BarkPayload = pushed.await_args.args[0]
    assert sent_payload.body == "hello"


async def test_service_send_propagates_error(
    hass: HomeAssistant, enable_custom_integrations
):
    entry = await _setup_entry(hass, enable_custom_integrations)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    button_entity_id = registry.async_get_entity_id(
        "button", DOMAIN, f"{entry.entry_id}_test_push"
    )
    assert button_entity_id is not None
    client = hass.data[DOMAIN][DATA_CLIENTS][entry.entry_id]
    with patch.object(
        client, "push", new=AsyncMock(side_effect=BarkAuthError("bad"))
    ):
        with pytest.raises(HomeAssistantError) as exc_info:
            await hass.services.async_call(
                DOMAIN,
                "send",
                {"message": "hello", "entity_id": button_entity_id},
                blocking=True,
            )
    assert exc_info.value.translation_domain == DOMAIN
    assert exc_info.value.translation_key == "push_failed"
    assert exc_info.value.translation_placeholders == {"error": "bad"}


async def test_service_send_via_entity_id_target(
    hass: HomeAssistant, enable_custom_integrations
):
    entry = await _setup_entry(hass, enable_custom_integrations)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    # The button entity belongs to this entry's device.
    button_entity_id = registry.async_get_entity_id(
        "button", DOMAIN, f"{entry.entry_id}_test_push"
    )
    assert button_entity_id is not None
    client = hass.data[DOMAIN][DATA_CLIENTS][entry.entry_id]
    with patch.object(client, "push", new=AsyncMock()) as pushed:
        await hass.services.async_call(
            DOMAIN,
            "send",
            {"message": "via entity", "entity_id": button_entity_id},
            blocking=True,
        )
    pushed.assert_awaited_once()


async def test_service_send_via_device_id_target(
    hass: HomeAssistant, enable_custom_integrations
):
    entry = await _setup_entry(hass, enable_custom_integrations)
    await hass.async_block_till_done()
    dreg = dr.async_get(hass)
    devices = dr.async_entries_for_config_entry(dreg, entry.entry_id)
    assert len(devices) == 1
    device_id = devices[0].id
    client = hass.data[DOMAIN][DATA_CLIENTS][entry.entry_id]
    with patch.object(client, "push", new=AsyncMock()) as pushed:
        await hass.services.async_call(
            DOMAIN,
            "send",
            {"message": "via device", "device_id": device_id},
            blocking=True,
        )
    pushed.assert_awaited_once()


async def test_service_send_via_area_id_target(
    hass: HomeAssistant, enable_custom_integrations
):
    entry = await _setup_entry(hass, enable_custom_integrations)
    await hass.async_block_till_done()
    dreg = dr.async_get(hass)
    devices = dr.async_entries_for_config_entry(dreg, entry.entry_id)
    device_id = devices[0].id
    from homeassistant.helpers import area_registry as ar

    area = ar.async_get(hass).async_create(name="Test Area")
    dreg.async_update_device(device_id, area_id=area.id)
    await hass.async_block_till_done()
    client = hass.data[DOMAIN][DATA_CLIENTS][entry.entry_id]
    with patch.object(client, "push", new=AsyncMock()) as pushed:
        await hass.services.async_call(
            DOMAIN,
            "send",
            {"message": "via area", "area_id": area.id},
            blocking=True,
        )
    pushed.assert_awaited_once()


async def test_service_send_area_respects_entity_area_override(
    hass: HomeAssistant, enable_custom_integrations
):
    """An entity explicitly assigned to another area is not targeted via its device's area."""
    entry = await _setup_entry(hass, enable_custom_integrations)
    await hass.async_block_till_done()
    dreg = dr.async_get(hass)
    devices = dr.async_entries_for_config_entry(dreg, entry.entry_id)
    device_id = devices[0].id
    registry = er.async_get(hass)
    button_entity_id = registry.async_get_entity_id(
        "button", DOMAIN, f"{entry.entry_id}_test_push"
    )
    from homeassistant.helpers import area_registry as ar

    area_reg = ar.async_get(hass)
    area_a = area_reg.async_create(name="Area A")
    area_b = area_reg.async_create(name="Area B")
    dreg.async_update_device(device_id, area_id=area_a.id)
    registry.async_update_entity(button_entity_id, area_id=area_b.id)
    await hass.async_block_till_done()
    with pytest.raises(HomeAssistantError) as exc_info:
        await hass.services.async_call(
            DOMAIN,
            "send",
            {"message": "x", "area_id": area_a.id},
            blocking=True,
        )
    assert exc_info.value.translation_key == "no_target"


async def test_service_send_none_sentinel_targets_nothing(
    hass: HomeAssistant, enable_custom_integrations
):
    entry = await _setup_entry(hass, enable_custom_integrations)
    await hass.async_block_till_done()
    with pytest.raises(HomeAssistantError) as exc_info:
        await hass.services.async_call(
            DOMAIN,
            "send",
            {"message": "x", "area_id": "none"},
            blocking=True,
        )
    assert exc_info.value.translation_key == "no_target"


async def test_service_send_all_sentinel_targets_all_clients(
    hass: HomeAssistant, enable_custom_integrations
):
    entry = await _setup_entry(hass, enable_custom_integrations)
    await hass.async_block_till_done()
    client = hass.data[DOMAIN][DATA_CLIENTS][entry.entry_id]
    with patch.object(client, "push", new=AsyncMock()) as pushed:
        await hass.services.async_call(
            DOMAIN,
            "send",
            {"message": "x", "entity_id": "all"},
            blocking=True,
        )
    pushed.assert_awaited_once()


class _NewAPIDevice:
    """Stub DeviceEntry as on HA >= 2026.7 (single config_entry_id)."""

    def __init__(self, ceid: str) -> None:
        self.config_entry_id = ceid

    @property
    def config_entries(self):
        raise AssertionError("deprecated DeviceEntry.config_entries must not be read")


async def test_service_send_device_new_api_does_not_touch_deprecated_attr(
    hass: HomeAssistant, enable_custom_integrations
):
    entry = await _setup_entry(hass, enable_custom_integrations)
    await hass.async_block_till_done()
    dreg = dr.async_get(hass)
    client = hass.data[DOMAIN][DATA_CLIENTS][entry.entry_id]
    with patch.object(dreg, "async_get", return_value=_NewAPIDevice(entry.entry_id)):
        with patch.object(client, "push", new=AsyncMock()) as pushed:
            await hass.services.async_call(
                DOMAIN,
                "send",
                {"message": "x", "device_id": "stub-device-id"},
                blocking=True,
            )
    pushed.assert_awaited_once()
