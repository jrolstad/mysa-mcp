"""Mysa thermostat REST API client.

Mysa has no official API. This wraps the reverse-engineered endpoints used by
the mobile app (see https://github.com/dlenski/mysotherm for the reference
work). Authentication is AWS Cognito (USER_SRP_AUTH); requests carry the
Cognito id_token in the `authorization` header *without* a `Bearer ` prefix.
"""

import os
import time
from typing import Any, Optional

import httpx
from pycognito import Cognito
from pycognito.exceptions import TokenVerificationException

BASE_URL = "https://app-prod.mysa.cloud"
TIMEOUT_SECONDS = 15.0

COGNITO_REGION = "us-east-1"
COGNITO_USER_POOL_ID = "us-east-1_GUFWfhI7g"
COGNITO_CLIENT_ID = "19efs8tgqe942atbqmot5m36t3"

DEFAULT_HEADERS = {
    "user-agent": "okhttp/4.11.0",
    "accept": "application/json",
}


class MysaClient:
    def __init__(self, username: Optional[str] = None, password: Optional[str] = None):
        self._username = username or os.environ["MYSA_USERNAME"]
        self._password = password or os.environ["MYSA_PASSWORD"]
        self._cognito: Optional[Cognito] = None
        self._id_token_exp: float = 0.0

    def _authenticate(self) -> None:
        u = Cognito(
            user_pool_id=COGNITO_USER_POOL_ID,
            client_id=COGNITO_CLIENT_ID,
            user_pool_region=COGNITO_REGION,
            username=self._username,
        )
        u.authenticate(password=self._password)
        self._cognito = u
        self._id_token_exp = self._token_exp(u.id_token)

    @staticmethod
    def _token_exp(jwt: str) -> float:
        import base64
        import json

        try:
            payload = jwt.split(".")[1]
            payload += "=" * (-len(payload) % 4)
            claims = json.loads(base64.urlsafe_b64decode(payload))
            return float(claims.get("exp", 0))
        except Exception:
            return 0.0

    def _ensure_token(self) -> str:
        if self._cognito is None:
            self._authenticate()
        elif time.time() > self._id_token_exp - 5:
            try:
                self._cognito.renew_access_token()
                self._id_token_exp = self._token_exp(self._cognito.id_token)
            except (TokenVerificationException, Exception):
                self._authenticate()
        assert self._cognito is not None
        return self._cognito.id_token

    def _headers(self) -> dict:
        return {**DEFAULT_HEADERS, "authorization": self._ensure_token()}

    async def _get(self, path: str) -> Any:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            resp = await client.get(f"{BASE_URL}{path}", headers=self._headers())
            if resp.status_code == 401:
                self._authenticate()
                resp = await client.get(f"{BASE_URL}{path}", headers=self._headers())
            resp.raise_for_status()
            return resp.json()

    async def list_devices(self) -> dict:
        """GET /devices — returns `DevicesObj` keyed by lowercase-no-colon MAC."""
        data = await self._get("/devices")
        return data.get("DevicesObj", {})

    async def get_all_device_states(self) -> dict:
        """GET /devices/state — returns `DeviceStatesObj` keyed by MAC."""
        data = await self._get("/devices/state")
        return data.get("DeviceStatesObj", {})

    async def get_device_state(self, device_id: str) -> dict:
        """GET /devices/state/{device_id} — returns the single-device `DeviceState` dict."""
        data = await self._get(f"/devices/state/{device_id}")
        return data.get("DeviceState", {})

    async def list_homes(self) -> list:
        """GET /homes — returns the `Homes` list."""
        data = await self._get("/homes")
        return data.get("Homes", [])
