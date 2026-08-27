from __future__ import annotations

import os

import pytest

from mock_server import MockNcinsServer
from ncins_client import NcinsClient, NcinsConfig

pytest_plugins = ["reporter"]

LIVE = os.getenv("NCINS_LIVE", "").strip().lower() in {"1", "true", "yes", "on"}


@pytest.fixture(scope="session")
def mock_server() -> MockNcinsServer:
    server = MockNcinsServer()
    server.start()
    yield server
    server.stop()


@pytest.fixture(scope="session")
def mock_base_url(mock_server: MockNcinsServer) -> str:
    return mock_server.base_url


@pytest.fixture(autouse=True)
def reset_mock_state(mock_server: MockNcinsServer) -> None:
    mock_server.reset()


@pytest.fixture
def client(mock_base_url: str, request: pytest.FixtureRequest) -> NcinsClient:
    """Клиент на локальный mock. Живой стенд — только тесты с маркером live."""
    ncins_client = NcinsClient(NcinsConfig.from_env(base_url=mock_base_url))
    request.node.http_calls = ncins_client.history
    return ncins_client
