"""Клиент ncins-core-api для NCINS-298 / NCINS-301 / NCINS-312 (путь подписания)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

RETRIEVE_METHODS_PATH = "/v1/sign/retrieve-available-methods"
INIT_SIGN_PATH = "/v1/sign/init"
SEND_LINK_PATH = "/v1/sign/send-link"

DEFAULT_BASE_URL = (
    "https://int.ufrulkint-api.moscow.alfaintra.net/ufr-eos-ul-ncins-core-api"
)
EXAMPLE_CUS = "UEM147"
EXAMPLE_ACUS = "XEIGMT"


def load_dotenv(path: str = ".env") -> None:
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


load_dotenv()


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class NcinsConfig:
    base_url: str
    timeout: float
    verify_ssl: bool
    user_id: str
    customer_id: str
    client_type: str
    channel_id: str
    cus: str
    acus: str

    @classmethod
    def from_env(cls, base_url: str | None = None) -> "NcinsConfig":
        return cls(
            base_url=(base_url or os.getenv("NCINS_BASE_URL") or DEFAULT_BASE_URL).rstrip(
                "/"
            ),
            timeout=float(os.getenv("NCINS_TIMEOUT", "60")),
            verify_ssl=_env_bool("NCINS_VERIFY_SSL", default=False),
            user_id=os.getenv("NCINS_A_USER_ID", "123456"),
            customer_id=os.getenv("NCINS_A_CUSTOMER_ID", "123456"),
            client_type=os.getenv("NCINS_A_CLIENT_TYPE", "UL"),
            channel_id=os.getenv("NCINS_A_CHANNEL_ID", "NIB"),
            cus=os.getenv("NCINS_CUS", EXAMPLE_CUS),
            acus=os.getenv("NCINS_ACUS", EXAMPLE_ACUS),
        )

    def ufr_headers(self) -> dict[str, str]:
        return {
            "A-userId": self.user_id,
            "A-customerId": self.customer_id,
            "A-clientType": self.client_type,
            "A-channelId": self.channel_id,
        }

    def sign_payload(
        self,
        extra: dict[str, Any] | None = None,
        omit: tuple[str, ...] = (),
        cus: str | None = None,
        acus: str | None = None,
    ) -> dict[str, Any]:
        """Тело из curl NCINS-298 / 301 / 312: cus + acus."""
        payload: dict[str, Any] = {
            "cus": self.cus if cus is None else cus,
            "acus": self.acus if acus is None else acus,
        }
        for key in omit:
            payload.pop(key, None)
        if extra:
            payload.update(extra)
        return payload


@dataclass
class HttpCall:
    method: str
    url: str
    request_headers: dict[str, str]
    request_body: Any
    status_code: int
    response_headers: dict[str, str]
    response_preview: str
    elapsed_ms: float


def _preview_response(response: requests.Response) -> str:
    content_type = (response.headers.get("Content-Type") or "").lower()
    if "pdf" in content_type or (response.content[:4] == b"%PDF"):
        magic = response.content[:8].decode("latin-1", errors="replace")
        return f"<PDF {len(response.content)} bytes, magic={magic!r}>"
    text = response.text
    if len(text) > 4000:
        return text[:4000] + "\n… [truncated]"
    return text


def extract_sign_types(body: dict[str, Any]) -> list[str]:
    """Нормализует signTypes: массив строк или объектов {type|Type}."""
    raw = body.get("signTypes")
    if raw is None:
        raw = body.get("SignTypes")
    if raw is None:
        return []
    if isinstance(raw, str):
        raw = [raw]
    types: list[str] = []
    for item in raw:
        if isinstance(item, str):
            types.append(item.upper())
        elif isinstance(item, dict):
            value = item.get("type") or item.get("Type") or item.get("signType") or ""
            types.append(str(value).upper())
    return types


def extract_status(body: dict[str, Any]) -> str:
    for key in ("status", "signStatus", "state"):
        value = body.get(key)
        if value:
            return str(value).upper()
    return ""


class NcinsClient:
    def __init__(self, config: NcinsConfig | None = None) -> None:
        self.config = config or NcinsConfig.from_env()
        self.history: list[HttpCall] = []
        self.session = requests.Session()
        self.session.verify = self.config.verify_ssl
        self.session.headers.update(self.config.ufr_headers())
        self.session.hooks["response"].append(self._capture)

    def _capture(self, response: requests.Response, *_args: Any, **_kwargs: Any) -> None:
        request_body: Any = None
        raw_body = response.request.body
        if raw_body:
            if isinstance(raw_body, bytes):
                try:
                    request_body = raw_body.decode("utf-8")
                except UnicodeDecodeError:
                    request_body = f"<{len(raw_body)} bytes>"
            else:
                request_body = raw_body
            if isinstance(request_body, str):
                try:
                    request_body = json.loads(request_body)
                except json.JSONDecodeError:
                    pass
        elapsed_ms = (
            response.elapsed.total_seconds() * 1000 if response.elapsed else 0.0
        )
        self.history.append(
            HttpCall(
                method=response.request.method or "",
                url=response.url,
                request_headers=dict(response.request.headers),
                request_body=request_body,
                status_code=response.status_code,
                response_headers=dict(response.headers),
                response_preview=_preview_response(response),
                elapsed_ms=elapsed_ms,
            )
        )

    def _url(self, path: str) -> str:
        return f"{self.config.base_url.rstrip('/')}/{path.lstrip('/')}"

    def _post_json(
        self,
        path: str,
        payload: dict[str, Any] | None,
        extra_headers: dict[str, str] | None = None,
        send_json: bool = True,
    ) -> requests.Response:
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        if extra_headers:
            headers.update(extra_headers)
        kwargs: dict[str, Any] = {
            "headers": headers,
            "timeout": self.config.timeout,
        }
        if send_json:
            kwargs["json"] = payload if payload is not None else {}
        return self.session.post(self._url(path), **kwargs)

    def retrieve_available_methods(
        self,
        payload: dict[str, Any] | None = None,
        extra_headers: dict[str, str] | None = None,
        send_json: bool = True,
        **payload_kwargs: Any,
    ) -> requests.Response:
        """NCINS-298: POST /v1/sign/retrieve-available-methods."""
        body = payload if payload is not None else self.config.sign_payload(**payload_kwargs)
        if payload is None and not send_json:
            body = None
        return self._post_json(
            RETRIEVE_METHODS_PATH,
            body,
            extra_headers=extra_headers,
            send_json=send_json,
        )

    def init_sign(
        self,
        payload: dict[str, Any] | None = None,
        extra_headers: dict[str, str] | None = None,
        send_json: bool = True,
        **payload_kwargs: Any,
    ) -> requests.Response:
        """NCINS-301: POST /v1/sign/init."""
        body = payload if payload is not None else self.config.sign_payload(**payload_kwargs)
        if payload is None and not send_json:
            body = None
        return self._post_json(
            INIT_SIGN_PATH,
            body,
            extra_headers=extra_headers,
            send_json=send_json,
        )

    def send_sign_link(
        self,
        payload: dict[str, Any] | None = None,
        extra_headers: dict[str, str] | None = None,
        send_json: bool = True,
        **payload_kwargs: Any,
    ) -> requests.Response:
        """NCINS-312: POST /v1/sign/send-link."""
        body = payload if payload is not None else self.config.sign_payload(**payload_kwargs)
        if payload is None and not send_json:
            body = None
        return self._post_json(
            SEND_LINK_PATH,
            body,
            extra_headers=extra_headers,
            send_json=send_json,
        )
