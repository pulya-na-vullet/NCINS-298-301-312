"""Локальный mock ncins-core-api: путь подписания NCINS-298 / 301 / 312."""

from __future__ import annotations

import json
import threading
import uuid
from copy import deepcopy
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from ncins_client import EXAMPLE_ACUS, EXAMPLE_CUS


UNKNOWN_CUS = "UNKNOWN99"
UNKNOWN_ACUS = "XXXXXX"
EMPTY_METHODS_CUS = "EMPTY01"
EMPTY_METHODS_ACUS = "EMPTYX1"
NO_FORM_CUS = "NOFORM1"
NO_FORM_ACUS = "NOFORMX"

PHONE_MASK = "+7 912 ***** 14"


@dataclass
class SignSession:
    cus: str
    acus: str
    has_application: bool = False
    has_form: bool = False
    operation_id: str | None = None
    sign_app_id: str | None = None
    methods: list[str] = field(default_factory=lambda: ["ELECTRONIC"])
    phone_mask: str = PHONE_MASK


def _seed_sessions() -> dict[str, SignSession]:
    ready = SignSession(
        cus=EXAMPLE_CUS,
        acus=EXAMPLE_ACUS,
        has_application=True,
        has_form=True,
        operation_id="FL20260827000001",
        methods=["ELECTRONIC"],
    )
    empty = SignSession(
        cus=EMPTY_METHODS_CUS,
        acus=EMPTY_METHODS_ACUS,
        has_application=True,
        has_form=True,
        operation_id="FL20260827000002",
        methods=[],
    )
    no_form = SignSession(
        cus=NO_FORM_CUS,
        acus=NO_FORM_ACUS,
        has_application=True,
        has_form=False,
    )
    return {
        ready.cus: ready,
        empty.cus: empty,
        no_form.cus: no_form,
    }


class MockState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.sessions: dict[str, SignSession] = _seed_sessions()

    def reset(self) -> None:
        with self.lock:
            self.sessions = _seed_sessions()

    def get(self, cus: str) -> SignSession | None:
        with self.lock:
            session = self.sessions.get(cus)
            return deepcopy(session) if session else None

    def update(self, cus: str, **changes: Any) -> SignSession | None:
        with self.lock:
            session = self.sessions.get(cus)
            if session is None:
                return None
            for key, value in changes.items():
                setattr(session, key, value)
            return deepcopy(session)


STATE = MockState()


class MockNcinsHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        return

    def _read_json(self) -> Any:
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(length) if length else b""
        if not raw:
            return None
        try:
            return json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return "__invalid__"

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json")

    def _require_json_dict(self) -> dict[str, Any] | None:
        content_type = (self.headers.get("Content-Type") or "").lower()
        if "application/json" not in content_type:
            self._send_json(400, {"code": "SOMETHING_WRONG", "message": "content-type must be application/json"})
            return None
        payload = self._read_json()
        if payload == "__invalid__" or not isinstance(payload, dict):
            self._send_json(400, {"code": "SOMETHING_WRONG", "message": "invalid json"})
            return None
        return payload

    def _require_cus_acus(self, payload: dict[str, Any]) -> tuple[str, str] | None:
        missing = [name for name in ("cus", "acus") if name not in payload]
        if missing:
            self._send_json(
                400,
                {"code": "SOMETHING_WRONG", "message": "bad request", "missing": missing},
            )
            return None
        cus = payload.get("cus")
        acus = payload.get("acus")
        if cus is None or str(cus).strip() == "" or acus is None or str(acus).strip() == "":
            self._send_json(
                400,
                {"code": "SOMETHING_WRONG", "message": "cus and acus are required"},
            )
            return None
        return str(cus), str(acus)

    def _session_or_redis_error(self, cus: str, acus: str) -> SignSession | None:
        session = STATE.get(cus)
        if session is None or not session.has_application:
            self._send_json(
                400,
                {
                    "code": "REDIS_NOT_FOUND",
                    "message": "Данные в Redis не найдены (application/signInfo)",
                },
            )
            return None
        if session.acus != acus:
            self._send_json(
                400,
                {"code": "SOMETHING_WRONG", "message": "acus does not match cached client"},
            )
            return None
        return session

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0].rstrip("/")
        if path in {
            "/v1/sign/retrieve-available-methods",
            "/v1/sign/retrieve-available-sign-methods",
        }:
            self._handle_retrieve_methods()
            return
        if path == "/v1/sign/init":
            self._handle_init()
            return
        if path in {"/v1/sign/send-link", "/v1/sign/send-sign-link"}:
            self._handle_send_link()
            return
        self._send_json(404, {"code": "NOT_FOUND", "message": "not found", "path": path})

    def do_GET(self) -> None:  # noqa: N802
        self._send_json(405, {"code": "METHOD_NOT_ALLOWED", "message": "method not allowed"})

    def _handle_retrieve_methods(self) -> None:
        payload = self._require_json_dict()
        if payload is None:
            return
        pair = self._require_cus_acus(payload)
        if pair is None:
            return
        cus, acus = pair
        session = self._session_or_redis_error(cus, acus)
        if session is None:
            return
        if not session.has_form or not session.operation_id:
            self._send_json(
                400,
                {
                    "code": "REDIS_NOT_FOUND",
                    "message": "Нет api-signInfo/api-managerInfo после generate-form",
                },
            )
            return
        self._send_json(
            200,
            {
                "signTypes": [{"type": item} for item in session.methods],
            },
        )

    def _handle_init(self) -> None:
        payload = self._require_json_dict()
        if payload is None:
            return
        pair = self._require_cus_acus(payload)
        if pair is None:
            return
        cus, acus = pair
        session = self._session_or_redis_error(cus, acus)
        if session is None:
            return
        if not session.has_form or not session.operation_id:
            self._send_json(
                400,
                {
                    "code": "REDIS_NOT_FOUND",
                    "message": "Нет данных generate-form / operationId",
                },
            )
            return
        sign_app_id = f"BRNCH_NCINS_{uuid.uuid4().hex}"
        updated = STATE.update(cus, sign_app_id=sign_app_id)
        assert updated is not None
        self._send_json(
            200,
            {
                "status": "SIGN_PROCESSING",
                "operationId": updated.operation_id,
                "signAppId": updated.sign_app_id,
            },
        )

    def _handle_send_link(self) -> None:
        payload = self._require_json_dict()
        if payload is None:
            return
        pair = self._require_cus_acus(payload)
        if pair is None:
            return
        cus, acus = pair
        session = self._session_or_redis_error(cus, acus)
        if session is None:
            return
        if not session.sign_app_id:
            self._send_json(
                400,
                {
                    "code": "SOMETHING_WRONG",
                    "message": "Нет signAppId SignOnline: сначала POST /v1/sign/init",
                },
            )
            return
        self._send_json(
            200,
            {"phoneNumberMask": session.phone_mask, "signAppId": session.sign_app_id},
        )


class MockNcinsServer:
    def __init__(self) -> None:
        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), MockNcinsHandler)
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        host, port = self._httpd.server_address[:2]
        return f"http://{host}:{port}"

    def start(self) -> str:
        STATE.reset()
        self._thread.start()
        return self.base_url

    def reset(self) -> None:
        STATE.reset()

    def stop(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
