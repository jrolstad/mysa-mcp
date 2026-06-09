"""Tests for the FastMCP server tools (cache + tool happy paths)."""

import time
from unittest.mock import AsyncMock, patch

import pytest

import server


@pytest.fixture(autouse=True)
def clear_cache():
    server._cache.clear()
    yield
    server._cache.clear()


@pytest.fixture
def mock_client():
    instance = AsyncMock()
    instance.list_devices.return_value = {"mac1": {"Id": "mac1", "Name": "Bedroom"}}
    instance.get_all_device_states.return_value = {
        "mac1": {"SetPoint": 22, "CorrectedTemp": 21.5}
    }
    instance.list_homes.return_value = [{"Id": "home1", "Name": "Home"}]
    with patch("mysa_client.MysaClient", return_value=instance) as ctor:
        yield ctor, instance


async def test_get_devices_returns_payload(mock_client):
    _ctor, instance = mock_client
    result = await server.get_devices()
    assert result == {"mac1": {"Id": "mac1", "Name": "Bedroom"}}
    instance.list_devices.assert_awaited_once()


async def test_get_current_state_returns_payload(mock_client):
    _ctor, instance = mock_client
    result = await server.get_current_state()
    assert result == {"mac1": {"SetPoint": 22, "CorrectedTemp": 21.5}}
    instance.get_all_device_states.assert_awaited_once()


async def test_get_device_state_serves_from_states_cache(mock_client):
    """get_device_state should reuse the cached all-states response — no extra API call."""
    _ctor, instance = mock_client
    await server.get_current_state()
    result = await server.get_device_state("mac1")
    assert result == {"SetPoint": 22, "CorrectedTemp": 21.5}
    assert instance.get_all_device_states.await_count == 1


async def test_get_device_state_returns_none_for_unknown_device(mock_client):
    result = await server.get_device_state("does-not-exist")
    assert result is None


async def test_get_homes_returns_payload(mock_client):
    _ctor, instance = mock_client
    result = await server.get_homes()
    assert result == [{"Id": "home1", "Name": "Home"}]
    instance.list_homes.assert_awaited_once()


async def test_cache_serves_repeat_calls_within_ttl(mock_client):
    _ctor, instance = mock_client
    await server.get_devices()
    await server.get_devices()
    instance.list_devices.assert_awaited_once()


async def test_cache_refetches_after_ttl_expires(mock_client):
    _ctor, instance = mock_client
    await server.get_devices()
    server._cache["devices"]["ts"] = time.time() - server.CACHE_MAX_AGE - 1
    await server.get_devices()
    assert instance.list_devices.await_count == 2


async def test_reset_cache_forces_refetch(mock_client):
    _ctor, instance = mock_client
    await server.get_devices()
    msg = await server.reset_cache()
    assert msg == "Cache cleared."
    await server.get_devices()
    assert instance.list_devices.await_count == 2


async def test_reset_cache_message():
    assert await server.reset_cache() == "Cache cleared."
