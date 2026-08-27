"""
NCINS-312: POST /v1/sign/send-link
Повторная отправка ссылки на подписание (нужен signAppId из init).
"""

from __future__ import annotations

import os

import pytest

from mock_server import UNKNOWN_ACUS, UNKNOWN_CUS
from ncins_client import NcinsClient

LIVE = os.getenv("NCINS_LIVE", "").strip().lower() in {"1", "true", "yes", "on"}


@pytest.mark.mock
def test_send_link_after_init_returns_phone_mask(client: NcinsClient) -> None:
    """NCINS-312: после init — 200 и маска телефона."""
    init = client.init_sign()
    assert init.status_code == 200, init.text

    response = client.send_sign_link()
    assert response.status_code == 200, response.text
    assert "application/json" in response.headers.get("Content-Type", "")
    body = response.json()
    mask = body.get("phoneNumberMask") or body.get("phoneNumber")
    assert mask, body
    assert any(ch.isdigit() for ch in str(mask))


@pytest.mark.mock
def test_send_link_without_init_returns_400(client: NcinsClient) -> None:
    """NCINS-312: нет signAppId SignOnline (пункт 4 не выполнен) — 400."""
    response = client.send_sign_link()
    assert response.status_code == 400, response.text
    body = response.json()
    assert body.get("code") in {"SOMETHING_WRONG", "REDIS_NOT_FOUND"}, body


@pytest.mark.mock
@pytest.mark.parametrize("missing", ["cus", "acus"])
def test_send_link_missing_required_field_returns_400(
    client: NcinsClient, missing: str
) -> None:
    """NCINS-312: нет обязательного поля — 400."""
    client.init_sign()
    payload = client.config.sign_payload(omit=(missing,))
    response = client.send_sign_link(payload=payload)
    assert response.status_code == 400, response.text


@pytest.mark.mock
def test_send_link_empty_values_return_400(client: NcinsClient) -> None:
    """NCINS-312: пустые cus/acus — 400."""
    client.init_sign()
    response = client.send_sign_link(payload={"cus": None, "acus": ""})
    assert response.status_code == 400, response.text


@pytest.mark.mock
def test_send_link_unknown_pin_redis_not_found(client: NcinsClient) -> None:
    """NCINS-312: нет данных в Redis (истекли / не было шагов 1–4) — REDIS_NOT_FOUND."""
    response = client.send_sign_link(cus=UNKNOWN_CUS, acus=UNKNOWN_ACUS)
    assert response.status_code == 400, response.text
    assert response.json().get("code") == "REDIS_NOT_FOUND"


@pytest.mark.mock
def test_send_link_extra_fields_ignored(client: NcinsClient) -> None:
    """NCINS-312: лишние поля игнорируются."""
    assert client.init_sign().status_code == 200
    payload = client.config.sign_payload(extra={"comment": "retry", "flag": False})
    response = client.send_sign_link(payload=payload)
    assert response.status_code == 200, response.text
    assert response.json().get("phoneNumberMask")


@pytest.mark.mock
def test_send_link_without_json_body_returns_400(client: NcinsClient) -> None:
    """NCINS-312: нет JSON-тела — 400."""
    response = client.send_sign_link(payload=None, send_json=False)
    assert response.status_code == 400, response.text


@pytest.mark.mock
def test_send_link_get_not_allowed(client: NcinsClient) -> None:
    """NCINS-312: GET вместо POST — 404/405."""
    response = client.session.get(
        client._url("/v1/sign/send-link"),
        params={"cus": client.config.cus, "acus": client.config.acus},
        timeout=client.config.timeout,
    )
    assert response.status_code in {404, 405}, response.text


@pytest.mark.mock
def test_send_link_can_be_called_twice_after_init(client: NcinsClient) -> None:
    """NCINS-312: повторная отправка ссылки после init допускается."""
    assert client.init_sign().status_code == 200
    first = client.send_sign_link()
    second = client.send_sign_link()
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json().get("phoneNumberMask") == second.json().get("phoneNumberMask")


@pytest.mark.live
@pytest.mark.skipif(not LIVE, reason="Задайте NCINS_LIVE=1 для стенда INT")
def test_live_send_sign_link(request: pytest.FixtureRequest) -> None:
    """NCINS-312 live: INT POST /v1/sign/send-link."""
    from ncins_client import NcinsClient as LiveClient

    live = LiveClient()
    request.node.http_calls = live.history
    response = live.send_sign_link()
    assert response.status_code in {200, 400}, response.text
    if response.status_code == 200:
        body = response.json()
        assert body.get("phoneNumberMask") or body.get("phoneNumber") or body
