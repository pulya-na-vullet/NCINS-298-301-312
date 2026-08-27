"""
NCINS-298: POST /v1/sign/retrieve-available-methods
Получение доступных способов подписания (проксирование в SignOnline).

Запуск mock: pytest -q
Запуск INT:  NCINS_LIVE=1 pytest -q -m live
"""

from __future__ import annotations

import os

import pytest

from mock_server import EMPTY_METHODS_ACUS, EMPTY_METHODS_CUS, NO_FORM_ACUS, NO_FORM_CUS, UNKNOWN_ACUS, UNKNOWN_CUS
from ncins_client import NcinsClient, extract_sign_types

LIVE = os.getenv("NCINS_LIVE", "").strip().lower() in {"1", "true", "yes", "on"}


@pytest.mark.mock
def test_retrieve_methods_returns_electronic(client: NcinsClient) -> None:
    """NCINS-298: для подготовленного клиента возвращается ELECTRONIC."""
    response = client.retrieve_available_methods()

    assert response.status_code == 200, response.text
    assert "application/json" in response.headers.get("Content-Type", "")
    body = response.json()
    types = extract_sign_types(body)
    assert "ELECTRONIC" in types, body
    assert "PAPER" not in types


@pytest.mark.mock
def test_retrieve_methods_empty_list_is_valid(client: NcinsClient) -> None:
    """NCINS-298: пустой список методов — валидный 200 (методов нет)."""
    response = client.retrieve_available_methods(cus=EMPTY_METHODS_CUS, acus=EMPTY_METHODS_ACUS)

    assert response.status_code == 200, response.text
    assert extract_sign_types(response.json()) == []


@pytest.mark.mock
@pytest.mark.parametrize("missing", ["cus", "acus"])
def test_retrieve_methods_missing_required_field_returns_400(
    client: NcinsClient, missing: str
) -> None:
    """NCINS-298: нет обязательного поля — 400."""
    payload = client.config.sign_payload(omit=(missing,))
    response = client.retrieve_available_methods(payload=payload)
    assert response.status_code == 400, response.text


@pytest.mark.mock
def test_retrieve_methods_empty_cus_returns_400(client: NcinsClient) -> None:
    """NCINS-298: пустой cus — 400."""
    response = client.retrieve_available_methods(payload={"cus": "", "acus": client.config.acus})
    assert response.status_code == 400, response.text


@pytest.mark.mock
def test_retrieve_methods_null_acus_returns_400(client: NcinsClient) -> None:
    """NCINS-298: acus=null — 400."""
    response = client.retrieve_available_methods(
        payload={"cus": client.config.cus, "acus": None}
    )
    assert response.status_code == 400, response.text


@pytest.mark.mock
def test_retrieve_methods_unknown_pin_redis_not_found(client: NcinsClient) -> None:
    """NCINS-298: нет данных в Redis — 400 REDIS_NOT_FOUND."""
    response = client.retrieve_available_methods(cus=UNKNOWN_CUS, acus=UNKNOWN_ACUS)
    assert response.status_code == 400, response.text
    body = response.json()
    assert body.get("code") == "REDIS_NOT_FOUND", body


@pytest.mark.mock
def test_retrieve_methods_without_generate_form_redis_not_found(client: NcinsClient) -> None:
    """NCINS-298: заявка есть, ПФ не сгенерирована — REDIS_NOT_FOUND."""
    response = client.retrieve_available_methods(cus=NO_FORM_CUS, acus=NO_FORM_ACUS)
    assert response.status_code == 400, response.text
    assert response.json().get("code") == "REDIS_NOT_FOUND"


@pytest.mark.mock
def test_retrieve_methods_extra_fields_ignored(client: NcinsClient) -> None:
    """NCINS-298: лишние поля игнорируются, запрос успешен."""
    payload = client.config.sign_payload(extra={"unexpected": {"nested": True}, "foo": 1})
    response = client.retrieve_available_methods(payload=payload)
    assert response.status_code == 200, response.text
    assert "ELECTRONIC" in extract_sign_types(response.json())


@pytest.mark.mock
def test_retrieve_methods_without_json_body_returns_400(client: NcinsClient) -> None:
    """NCINS-298: нет JSON-тела — 400."""
    response = client.retrieve_available_methods(payload=None, send_json=False)
    assert response.status_code == 400, response.text


@pytest.mark.mock
def test_retrieve_methods_get_not_allowed(client: NcinsClient) -> None:
    """NCINS-298: GET вместо POST — 404/405."""
    response = client.session.get(
        client._url("/v1/sign/retrieve-available-methods"),
        params={"cus": client.config.cus, "acus": client.config.acus},
        timeout=client.config.timeout,
    )
    assert response.status_code in {404, 405}, response.text


@pytest.mark.live
@pytest.mark.skipif(not LIVE, reason="Задайте NCINS_LIVE=1 для стенда INT")
def test_live_retrieve_available_methods(request: pytest.FixtureRequest) -> None:
    """NCINS-298 live: INT POST /v1/sign/retrieve-available-methods."""
    from ncins_client import NcinsClient as LiveClient

    live = LiveClient()
    request.node.http_calls = live.history
    response = live.retrieve_available_methods()
    assert response.status_code in {200, 400}, response.text
    if response.status_code == 200:
        types = extract_sign_types(response.json())
        assert isinstance(types, list)
        return
    body = response.json() if response.headers.get("Content-Type", "").startswith("application/json") else {}
    assert body.get("code") in {"REDIS_NOT_FOUND", "SOMETHING_WRONG"} or "REDIS" in response.text.upper()
