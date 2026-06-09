#!/usr/bin/env python3
"""Mysa Thermostat MCP Server — read-only access to current device state."""

import os
import time
from typing import Optional

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

load_dotenv()

mcp = FastMCP("mysa")

CACHE_MAX_AGE = 5 * 60  # 5 minutes
_cache: dict = {}


def _cache_get(key: str):
    entry = _cache.get(key)
    if entry and (time.time() - entry["ts"]) < CACHE_MAX_AGE:
        return entry["data"]
    return None


def _cache_set(key: str, data) -> None:
    _cache[key] = {"ts": time.time(), "data": data}


async def _fetch_devices() -> dict:
    cached = _cache_get("devices")
    if cached is not None:
        return cached
    from mysa_client import MysaClient
    result = await MysaClient().list_devices()
    _cache_set("devices", result)
    return result


async def _fetch_states() -> dict:
    cached = _cache_get("states")
    if cached is not None:
        return cached
    from mysa_client import MysaClient
    result = await MysaClient().get_all_device_states()
    _cache_set("states", result)
    return result


@mcp.tool()
async def get_devices() -> dict:
    """
    List all Mysa thermostats on the account.

    Returns a dict keyed by device ID (lowercase-no-colon WiFi MAC). Each entry
    includes `Id`, `Name` (the room/zone label), `Model`, `Format` (temperature
    unit shown in the app), and `TimeZone`. Use the device ID as the `device_id`
    argument for the other tools.
    """
    return await _fetch_devices()


@mcp.tool()
async def get_current_state() -> dict:
    """
    Get current state for every thermostat on the account in one call.

    This is the best default for "what's the temperature in each room." Returns
    a dict keyed by device ID. Each device state contains fields that may be
    either bare values or `{"v": value, "t": timestamp}` wrappers:

    - `SensorTemp` / `CorrectedTemp`: ambient temperature in °C
    - `SetPoint`: target temperature in °C
    - `Humidity`: relative humidity %
    - `Duty`: heating duty cycle 0.0–1.0 (fraction of recent time heating)
    - `Current`: amps drawn by the heater
    - `LineVoltage` / `Voltage`: volts
    - `Brightness`, `Lock`, `Rssi`: display/lock/wifi-signal state
    - `Timestamp`: last-report time

    Conventions:
    - Mysa is **heat-only** — there is no mode field.
    - `-1` means missing/invalid for a given field.
    - Timestamps `t` are inconsistently seconds or milliseconds; treat
      values > 1_073_741_824 as ms.
    """
    return await _fetch_states()


@mcp.tool()
async def get_device_state(device_id: str) -> Optional[dict]:
    """
    Get current state for a single thermostat by device ID.

    Resolves from the cached all-devices state response when present (no extra
    API call). Returns the device's state dict, or None if the device ID is not
    on the account. See `get_current_state` for field meanings.

    Args:
        device_id: The thermostat's device ID (lowercase-no-colon MAC) from
            `get_devices()`.
    """
    states = await _fetch_states()
    return states.get(device_id)


@mcp.tool()
async def get_homes() -> list:
    """
    List homes/locations on the account.

    Small payload occasionally useful for grouping devices by physical location.
    """
    cached = _cache_get("homes")
    if cached is not None:
        return cached
    from mysa_client import MysaClient
    result = await MysaClient().list_homes()
    _cache_set("homes", result)
    return result


@mcp.tool()
async def reset_cache() -> str:
    """Clear all cached Mysa data, forcing fresh data on the next request."""
    _cache.clear()
    return "Cache cleared."


if __name__ == "__main__":
    transport = os.environ.get("MCP_TRANSPORT", "stdio")
    if transport == "streamable-http":
        mcp.run(transport="streamable-http")
    else:
        mcp.run()
