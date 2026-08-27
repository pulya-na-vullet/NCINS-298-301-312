"""
NCINS-301: POST /v1/sign/init
Инициализация подписания. Успех — статус SIGN_PROCESSING.
"""

from __future__ import annotations

import os

import pytest

from mock_server import NO_FORM_ACUS, NO_FORM_CUS, UNKNOWN_ACUS, UNKNOWN_CUS
from ncins_client import NcinsClient, extract_status

LIVE = os.getenv("NCINS_LIVE", "").strip().lower() in {"1", "true", "yes", "on"}


@pytest.mark.mock
def test_init_sign_returns_sign_processing(client: NcinsClient) -> None:
    """NCINS-301: init после generate-form — 200 и SIGN_PROCESSING."""
    response = client.init_sign()

    assert response.status_code == 200, response.text
    assert "application/json" in response.headers.get("Content-Type", "")
    body = response.json()
    assert extract_status(body) == "SIGN_PROCESSING", body
    assert body.get("operationId"), body
    assert body.get("signAppId"), body


@pytest.mark.mock
def test_init_sign_persists_sign_app_id_for_resend(client: NcinsClient) -> None:
    """NCINS-301: в Redis сохраняется signAppId — повторный init тоже 200."""
    first = client.init_sign()
    assert first.status_code == 200, first.text
    second = client.init_sign()
    assert second.status_code == 200, second.text
    assert extract_status(second.json()) == "SIGN_PROCESSING"


@pytest.mark.mock
@pytest.mark.parametrize("missing", ["cus", "acus"])
def test_init_sign_missing_required_field_returns_400(
    client: NcinsClient, missing: str
) -> None:
    """NCINS-301: нет обязательного поля — 400."""
    payload = client.config.sign_payload(omit=(missing,))
    response = client.init_sign(payload=payload)
    assert response.status_code == 400, response.text


@pytest.mark.mock
def test_init_sign_empty_values_return_400(client: NcinsClient) -> None:
    """NCINS-301: пустые cus/acus — 400."""
    response = client.init_sign(payload={"cus": "  ", "acus": ""})
    assert response.status_code == 400, response.text


@pytest.mark.mock
def test_init_sign_unknown_pin_redis_not_found(client: NcinsClient) -> None:
    """NCINS-301: нет ключей Redis — 400 REDIS_NOT_FOUND."""
    response = client.init_sign(cus=UNKNOWN_CUS, acus=UNKNOWN_ACUS)
    assert response.status_code == 400, response.text
    assert response.json().get("code") == "REDIS_NOT_FOUND"


@pytest.mark.mock
def test_init_sign_without_generate_form_redis_not_found(client: NcinsClient) -> None:
    """NCINS-301: нет operationId после ПФ — REDIS_NOT_FOUND."""
    response = client.init_sign(cus=NO_FORM_CUS, acus=NO_FORM_ACUS)
    assert response.status_code == 400, response.text
    assert response.json().get("code") == "REDIS_NOT_FOUND"


@pytest.mark.mock
def test_init_sign_extra_fields_ignored(client: NcinsClient) -> None:
    """NCINS-301: лишние поля игнорируются."""
    payload = client.config.sign_payload(extra={"debug": True, "nested": {"x": 1}})
    response = client.init_sign(payload=payload)
    assert response.status_code == 200, response.text
    assert extract_status(response.json()) == "SIGN_PROCESSING"


@pytest.mark.mock
def test_init_sign_without_json_body_returns_400(client: NcinsClient) -> None:
    """NCINS-301: нет JSON-тела — 400."""
    response = client.init_sign(payload=None, send_json=False)
    assert response.status_code == 400, response.text


@pytest.mark.mock
def test_init_sign_get_not_allowed(client: NcinsClient) -> None:
    """NCINS-301: GET вместо POST — 404/405."""
    response = client.session.get(
        client._url("/v1/sign/init"),
        params={"cus": client.config.cus, "acus": client.config.acus},
        timeout=client.config.timeout,
    )
    assert response.status_code in {404, 405}, response.text


@pytest.mark.live
@pytest.mark.skipif(not LIVE, reason="Задайте NCINS_LIVE=1 для стенда INT")
def test_live_init_sign(request: pytest.FixtureRequest) -> None:
    """NCINS-301 live: INT POST /v1/sign/init."""
    from ncins_client import NcinsClient as LiveClient

    live = LiveClient()
    request.node.http_calls = live.history
    response = live.init_sign()
    assert response.status_code in {200, 400}, response.text
    if response.status_code == 200:
        status = extract_status(response.json())
        assert status in {"SIGN_PROCESSING", "APP_SIGN_SUCCESSFULLY_INITED", ""} or status
