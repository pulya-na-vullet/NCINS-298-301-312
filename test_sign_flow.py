"""Сквозной путь подписания: NCINS-298 → NCINS-301 → NCINS-312."""

from __future__ import annotations

import os

import pytest

from ncins_client import INIT_SIGN_PATH, RETRIEVE_METHODS_PATH, SEND_LINK_PATH, NcinsClient, NcinsConfig, extract_sign_types, extract_status

LIVE = os.getenv("NCINS_LIVE", "").strip().lower() in {"1", "true", "yes", "on"}


@pytest.mark.mock
def test_sign_path_retrieve_then_init_then_send_link(client: NcinsClient) -> None:
    """Путь подписания: методы ELECTRONIC → init SIGN_PROCESSING → send-link маска телефона."""
    methods = client.retrieve_available_methods()
    assert methods.status_code == 200, methods.text
    assert "ELECTRONIC" in extract_sign_types(methods.json()), methods.text

    init = client.init_sign()
    assert init.status_code == 200, init.text
    body = init.json()
    assert extract_status(body) == "SIGN_PROCESSING", body
    assert body.get("operationId")

    send = client.send_sign_link()
    assert send.status_code == 200, send.text
    assert send.json().get("phoneNumberMask")


@pytest.mark.mock
def test_sign_path_send_link_blocked_before_electronic_init(client: NcinsClient) -> None:
    """Путь подписания: send-link до init нельзя (нет id SignOnline)."""
    methods = client.retrieve_available_methods()
    assert methods.status_code == 200, methods.text
    send = client.send_sign_link()
    assert send.status_code == 400, send.text


def test_client_builds_sign_urls() -> None:
    """Служебное: URL трёх методов подписания сохраняют префикс сервиса."""
    client = NcinsClient(
        NcinsConfig.from_env(base_url="http://example.local/ufr-eos-ul-ncins-core-api")
    )
    assert (
        client._url(RETRIEVE_METHODS_PATH)
        == "http://example.local/ufr-eos-ul-ncins-core-api/v1/sign/retrieve-available-methods"
    )
    assert (
        client._url(INIT_SIGN_PATH)
        == "http://example.local/ufr-eos-ul-ncins-core-api/v1/sign/init"
    )
    assert (
        client._url(SEND_LINK_PATH)
        == "http://example.local/ufr-eos-ul-ncins-core-api/v1/sign/send-link"
    )
    payload = client.config.sign_payload()
    assert payload["cus"]
    assert payload["acus"]


@pytest.mark.live
@pytest.mark.skipif(not LIVE, reason="Задайте NCINS_LIVE=1 для стенда INT")
def test_live_sign_path(request: pytest.FixtureRequest) -> None:
    """Live: 298 retrieve → 301 init → 312 send-link на INT."""
    live = NcinsClient()
    request.node.http_calls = live.history
    methods = live.retrieve_available_methods()
    if methods.status_code != 200:
        pytest.skip(f"retrieve-methods недоступен на стенде: {methods.status_code} {methods.text[:200]}")
    types = extract_sign_types(methods.json())
    if "ELECTRONIC" not in types:
        pytest.skip(f"нет ELECTRONIC в signTypes: {methods.text[:200]}")
    init = live.init_sign()
    assert init.status_code == 200, init.text
    send = live.send_sign_link()
    assert send.status_code == 200, send.text
