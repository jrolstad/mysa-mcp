"""Tests for the Mysa REST API client."""

import base64
import json
import time
from unittest.mock import MagicMock, patch

import httpx
import pytest
import respx

from mysa_client import BASE_URL, MysaClient


def _make_jwt(exp: float) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"none"}').rstrip(b"=").decode()
    payload = base64.urlsafe_b64encode(json.dumps({"exp": exp}).encode()).rstrip(b"=").decode()
    return f"{header}.{payload}.sig"


def _mock_cognito(exp: float | None = None) -> MagicMock:
    if exp is None:
        exp = time.time() + 3600
    m = MagicMock()
    m.id_token = _make_jwt(exp)
    m.access_token = "access-token-value"
    m.refresh_token = "refresh-token-value"
    return m


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("MYSA_USERNAME", "test@example.com")
    monkeypatch.setenv("MYSA_PASSWORD", "test-password")
    return MysaClient()


async def test_authorization_header_has_no_bearer_prefix(client):
    cognito = _mock_cognito()
    with patch("mysa_client.Cognito", return_value=cognito):
        with respx.mock(base_url=BASE_URL) as mock:
            route = mock.get("/devices").mock(
                return_value=httpx.Response(200, json={"DevicesObj": {}})
            )
            await client.list_devices()
            sent = route.calls.last.request.headers["authorization"]
            assert sent == cognito.id_token
            assert not sent.lower().startswith("bearer ")


async def test_default_headers_match_mobile_app(client):
    cognito = _mock_cognito()
    with patch("mysa_client.Cognito", return_value=cognito):
        with respx.mock(base_url=BASE_URL) as mock:
            route = mock.get("/devices").mock(
                return_value=httpx.Response(200, json={"DevicesObj": {}})
            )
            await client.list_devices()
            headers = route.calls.last.request.headers
            assert headers["user-agent"] == "okhttp/4.11.0"
            assert headers["accept"] == "application/json"


async def test_token_refresh_when_within_5_seconds_of_expiry(client):
    cognito = _mock_cognito(exp=time.time() + 2)
    with patch("mysa_client.Cognito", return_value=cognito):
        with respx.mock(base_url=BASE_URL) as mock:
            mock.get("/devices").mock(
                return_value=httpx.Response(200, json={"DevicesObj": {}})
            )
            await client.list_devices()
            cognito.id_token = _make_jwt(time.time() + 3600)
            await client.list_devices()
            cognito.renew_access_token.assert_called_once()


async def test_no_refresh_when_token_is_fresh(client):
    cognito = _mock_cognito(exp=time.time() + 3600)
    with patch("mysa_client.Cognito", return_value=cognito):
        with respx.mock(base_url=BASE_URL) as mock:
            mock.get("/devices").mock(
                return_value=httpx.Response(200, json={"DevicesObj": {}})
            )
            await client.list_devices()
            await client.list_devices()
            cognito.renew_access_token.assert_not_called()


async def test_401_triggers_reauthentication_and_retry(client):
    cognito = _mock_cognito()
    with patch("mysa_client.Cognito", return_value=cognito) as cognito_ctor:
        with respx.mock(base_url=BASE_URL) as mock:
            mock.get("/devices").mock(
                side_effect=[
                    httpx.Response(401),
                    httpx.Response(200, json={"DevicesObj": {"abc": {"Id": "abc"}}}),
                ]
            )
            result = await client.list_devices()
            assert result == {"abc": {"Id": "abc"}}
            assert cognito_ctor.call_count == 2


async def test_list_devices_unwraps_devices_obj(client):
    cognito = _mock_cognito()
    with patch("mysa_client.Cognito", return_value=cognito):
        with respx.mock(base_url=BASE_URL) as mock:
            mock.get("/devices").mock(
                return_value=httpx.Response(
                    200,
                    json={"DevicesObj": {"mac1": {"Id": "mac1", "Name": "Living Room"}}},
                )
            )
            assert await client.list_devices() == {
                "mac1": {"Id": "mac1", "Name": "Living Room"}
            }


async def test_list_devices_returns_empty_dict_when_key_missing(client):
    cognito = _mock_cognito()
    with patch("mysa_client.Cognito", return_value=cognito):
        with respx.mock(base_url=BASE_URL) as mock:
            mock.get("/devices").mock(return_value=httpx.Response(200, json={}))
            assert await client.list_devices() == {}


async def test_get_all_device_states_unwraps_device_states_obj(client):
    cognito = _mock_cognito()
    with patch("mysa_client.Cognito", return_value=cognito):
        with respx.mock(base_url=BASE_URL) as mock:
            mock.get("/devices/state").mock(
                return_value=httpx.Response(
                    200, json={"DeviceStatesObj": {"mac1": {"SetPoint": 22}}}
                )
            )
            assert await client.get_all_device_states() == {"mac1": {"SetPoint": 22}}


async def test_get_device_state_unwraps_device_state(client):
    cognito = _mock_cognito()
    with patch("mysa_client.Cognito", return_value=cognito):
        with respx.mock(base_url=BASE_URL) as mock:
            mock.get("/devices/state/mac1").mock(
                return_value=httpx.Response(200, json={"DeviceState": {"SetPoint": 22}})
            )
            assert await client.get_device_state("mac1") == {"SetPoint": 22}


async def test_list_homes_unwraps_homes_list(client):
    cognito = _mock_cognito()
    with patch("mysa_client.Cognito", return_value=cognito):
        with respx.mock(base_url=BASE_URL) as mock:
            mock.get("/homes").mock(
                return_value=httpx.Response(200, json={"Homes": [{"Id": "home1"}]})
            )
            assert await client.list_homes() == [{"Id": "home1"}]


async def test_token_exp_returns_zero_for_malformed_jwt(client):
    assert MysaClient._token_exp("not-a-jwt") == 0.0
