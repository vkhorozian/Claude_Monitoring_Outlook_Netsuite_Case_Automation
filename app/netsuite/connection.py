from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin

import requests
from dotenv import load_dotenv
from oauthlib.oauth1 import SIGNATURE_HMAC_SHA256, SIGNATURE_TYPE_AUTH_HEADER
from requests_oauthlib import OAuth1

REST_API_PREFIX = "/services/rest"
RECORD_API_PREFIX = f"{REST_API_PREFIX}/record/v1"
QUERY_API_PREFIX = f"{REST_API_PREFIX}/query/v1"


class NetSuiteError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        payload: Any = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


@dataclass(frozen=True)
class NetSuiteCredentials:
    account_id: str
    consumer_key: str
    consumer_secret: str
    token_id: str
    token_secret: str

    @property
    def realm(self) -> str:
        return self.account_id.strip().replace("-", "_").upper()

    @property
    def host_prefix(self) -> str:
        return self.account_id.strip().replace("_", "-").lower()

    @classmethod
    def from_env(cls, *, dotenv: bool = True) -> NetSuiteCredentials:
        if dotenv:
            load_dotenv()

        values = {
            "account_id": os.getenv("NETSUITE_ACCOUNT_ID", ""),
            "consumer_key": os.getenv("NETSUITE_CONSUMER_KEY", ""),
            "consumer_secret": os.getenv("NETSUITE_CONSUMER_SECRET", ""),
            "token_id": os.getenv("NETSUITE_TOKEN_ID", ""),
            "token_secret": os.getenv("NETSUITE_TOKEN_SECRET", ""),
        }
        missing = [name for name, value in values.items() if not value.strip()]
        if missing:
            env_names = ", ".join(f"NETSUITE_{name.upper()}" for name in missing)
            raise NetSuiteError(f"Missing required NetSuite credentials: {env_names}")
        return cls(**{key: value.strip() for key, value in values.items()})


class NetSuiteConnection:
    """Token-based (OAuth 1.0a HMAC-SHA256) client for NetSuite REST APIs."""

    def __init__(
        self,
        credentials: NetSuiteCredentials,
        *,
        timeout: float | tuple[float, float] = (10, 30),
    ) -> None:
        self.credentials = credentials
        self.timeout = timeout
        self.base_url = (
            f"https://{credentials.host_prefix}.suitetalk.api.netsuite.com"
        )
        self._session = requests.Session()
        self._session.auth = OAuth1(
            client_key=credentials.consumer_key,
            client_secret=credentials.consumer_secret,
            resource_owner_key=credentials.token_id,
            resource_owner_secret=credentials.token_secret,
            realm=credentials.realm,
            signature_method=SIGNATURE_HMAC_SHA256,
            signature_type=SIGNATURE_TYPE_AUTH_HEADER,
        )
        self._session.headers.update(
            {
                "Accept": "application/json",
                "Content-Type": "application/json",
            }
        )

    @classmethod
    def from_env(
        cls,
        *,
        dotenv: bool = True,
        timeout: float | tuple[float, float] = (10, 30),
    ) -> NetSuiteConnection:
        return cls(NetSuiteCredentials.from_env(dotenv=dotenv), timeout=timeout)

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        url = path if path.startswith("http") else urljoin(self.base_url, path)
        try:
            response = self._session.request(
                method=method.upper(),
                url=url,
                params=params,
                json=json,
                headers=headers,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise NetSuiteError(f"NetSuite request failed: {exc}") from exc
        return self._parse_response(response)

    def test_connection(self) -> dict[str, Any]:
        """Verify TBA credentials with a lightweight support case list."""
        payload = self.list_records("supportCase", limit=1)
        return {
            "ok": True,
            "account_id": self.credentials.realm,
            "host": self.base_url,
            "total_cases": payload.get("totalResults") if isinstance(payload, dict) else None,
        }

    def get_record(self, record_type: str, internal_id: str | int) -> dict[str, Any]:
        return self.request("GET", f"{RECORD_API_PREFIX}/{record_type}/{internal_id}")

    def list_records(
        self,
        record_type: str,
        *,
        limit: int = 20,
        offset: int = 0,
        q: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"limit": limit, "offset": offset}
        if q:
            params["q"] = q
        return self.request("GET", f"{RECORD_API_PREFIX}/{record_type}", params=params)

    def suiteql(self, query: str, *, limit: int = 100, offset: int = 0) -> dict[str, Any]:
        return self.request(
            "POST",
            f"{QUERY_API_PREFIX}/suiteql",
            params={"limit": limit, "offset": offset},
            json={"q": query},
            headers={"Prefer": "transient"},
        )

    def create_record(self, record_type: str, body: dict[str, Any]) -> str:
        url = urljoin(self.base_url, f"{RECORD_API_PREFIX}/{record_type}")
        try:
            response = self._session.request(
                "POST",
                url,
                json=body,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise NetSuiteError(f"NetSuite request failed: {exc}") from exc

        if response.status_code in {200, 201, 204}:
            new_id = _id_from_location(response.headers.get("Location", ""))
            if not new_id:
                raise NetSuiteError(
                    "NetSuite created the record but did not return a Location id"
                )
            return new_id

        return self._parse_response(response)

    def update_record(self, record_type: str, internal_id: str | int, body: dict[str, Any]) -> Any:
        return self.request(
            "PATCH",
            f"{RECORD_API_PREFIX}/{record_type}/{internal_id}",
            json=body,
        )

    @staticmethod
    def _parse_response(response: requests.Response) -> Any:
        if response.status_code == 204:
            return None

        try:
            payload = response.json() if response.content else None
        except ValueError:
            payload = response.text

        if response.ok:
            return payload

        details = _error_detail(payload) or response.text or response.reason
        raise NetSuiteError(
            f"NetSuite request failed ({response.status_code}): {details}",
            status_code=response.status_code,
            payload=payload,
        )


def _id_from_location(location: str) -> str:
    path = (location or "").split("?", 1)[0].rstrip("/")
    if not path:
        return ""
    return path.split("/")[-1]


def _error_detail(payload: Any) -> str | None:
    if not isinstance(payload, dict):
        return str(payload) if payload else None

    parts = [payload.get("title"), payload.get("o:errorCode")]
    error_details = payload.get("o:errorDetails") or []
    for item in error_details:
        if isinstance(item, dict):
            parts.append(item.get("detail") or item.get("o:errorCode"))
    parts.append(payload.get("detail"))
    return " | ".join(part for part in parts if part)
