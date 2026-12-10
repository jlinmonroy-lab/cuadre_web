"""SPEC-W-011 hito 4 · `POST /mcp` por HTTP: descubrimiento, notificaciones, métodos y cuerpos no admitidos y errores JSON-RPC (D-01, D-11, AC-01 y AC-05)."""

import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cuadre.mcp.registry import tool_catalog
from tests.api.conftest import FakeJwksClient
from tests.mcp.conftest import McpApi, build_app

NO_STORE = "private, no-store"


def assert_no_store(response: Any) -> None:
    assert response.headers["cache-control"] == NO_STORE


def test_initialize_then_tools_list_without_a_session(mcp: McpApi) -> None:
    token = mcp.token(mcp.cast.alicia)
    init = mcp.rpc(
        "initialize",
        {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}},
        token,
    )
    assert init.status_code == 200 and init.headers["content-type"].startswith("application/json")
    assert init.json() == {
        "jsonrpc": "2.0",
        "id": 1,
        "result": {
            "protocolVersion": "2025-06-18",
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "cuadre-web", "version": "1.2.0"},
        },
    }
    assert "mcp-session-id" not in init.headers
    listing = mcp.rpc("tools/list", None, token, rid=2)
    assert listing.status_code == 200 and "mcp-session-id" not in listing.headers
    assert listing.json()["result"] == {"tools": tool_catalog()}
    for response in (init, listing):
        assert_no_store(response)


def test_ping_answers_an_empty_result(mcp: McpApi) -> None:
    response = mcp.rpc("ping", None, mcp.token(mcp.cast.alicia), rid="abc")
    assert response.json() == {"jsonrpc": "2.0", "id": "abc", "result": {}}


@pytest.mark.parametrize(
    ("asked", "agreed"), [("2025-03-26", "2025-03-26"), ("2024-11-05", "2025-06-18"), (None, "2025-06-18")]
)
def test_the_protocol_version_is_negotiated(mcp: McpApi, asked: str | None, agreed: str) -> None:
    params = {} if asked is None else {"protocolVersion": asked}
    response = mcp.rpc("initialize", params, mcp.token(mcp.cast.alicia))
    assert response.json()["result"]["protocolVersion"] == agreed


def test_a_notification_gets_202_and_no_body_and_nothing_else_is_executed(mcp: McpApi) -> None:
    token = mcp.token(mcp.cast.alicia)
    response = mcp.post({"jsonrpc": "2.0", "method": "notifications/initialized"}, token)
    assert response.status_code == 202 and response.content == b""
    assert_no_store(response)
    # Una llamada a una herramienta sin `id` es una notificación: se acepta y no se ejecuta.
    ignored = mcp.post(
        {"jsonrpc": "2.0", "method": "tools/call", "params": {"name": "resumen_anio", "arguments": {"anio": 2026}}},
        token,
    )
    assert ignored.status_code == 202 and ignored.content == b""


@pytest.mark.parametrize("method", ["GET", "PUT", "PATCH", "DELETE"])
def test_the_other_methods_get_405_with_allow_post(mcp: McpApi, method: str) -> None:
    response = mcp.client.request(method, "/mcp", headers={"Authorization": f"Bearer {mcp.token(mcp.cast.alicia)}"})
    assert response.status_code == 405
    assert response.headers["allow"] == "POST" and response.headers["content-type"].startswith(
        "application/problem+json"
    )
    assert response.json()["code"] == "method_not_allowed"
    assert_no_store(response)


def test_any_origin_is_forbidden_even_with_a_valid_token(mcp: McpApi) -> None:
    response = mcp.post(
        {"jsonrpc": "2.0", "id": 1, "method": "ping"},
        mcp.token(mcp.cast.alicia),
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403 and response.json()["code"] == "forbidden"
    assert_no_store(response)


@pytest.mark.parametrize(
    "content_type", ["text/plain", "application/x-www-form-urlencoded", "application/jsonx", "multipart/form-data", ""]
)
def test_a_body_that_is_not_json_gets_415(mcp: McpApi, content_type: str) -> None:
    sent = {"Authorization": f"Bearer {mcp.token(mcp.cast.alicia)}"}
    if content_type:
        sent["Content-Type"] = content_type
    response = mcp.client.post("/mcp", content=b'{"jsonrpc":"2.0","id":1,"method":"ping"}', headers=sent)
    assert response.status_code == 415 and response.json()["code"] == "unsupported_media_type"
    assert_no_store(response)


def test_a_json_content_type_with_charset_is_accepted(mcp: McpApi) -> None:
    body = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    response = mcp.post(body, mcp.token(mcp.cast.alicia), headers={"Content-Type": "Application/JSON; charset=utf-8"})
    assert response.status_code == 200


def test_a_body_over_64_kb_gets_413_by_content_length_and_when_streamed(mcp: McpApi) -> None:
    token = mcp.token(mcp.cast.alicia)
    big = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {"pad": "x" * 70_000}})
    declared = mcp.post(big, token)
    assert declared.status_code == 413 and declared.json()["code"] == "payload_too_large"
    assert_no_store(declared)

    def chunks() -> Iterator[bytes]:  # sin Content-Length: se corta al pasar del tope
        for start in range(0, len(big), 8192):
            yield big[start : start + 8192].encode()

    streamed = mcp.client.post(
        "/mcp", content=chunks(), headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"}
    )
    assert streamed.status_code == 413


def test_a_body_just_under_the_limit_is_accepted(mcp: McpApi) -> None:
    padding = "x" * (64 * 1024 - 100)
    response = mcp.post(
        {"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {"pad": padding}}, mcp.token(mcp.cast.alicia)
    )
    assert response.status_code == 200 and response.json()["result"] == {}


@pytest.mark.parametrize(
    ("body", "code"),
    [
        (b"{", -32700),
        (b"", -32700),
        (b"[]", -32600),
        (b'[{"jsonrpc":"2.0","id":1,"method":"ping"}]', -32600),
        (b'{"id":1,"method":"ping"}', -32600),
        (b'{"jsonrpc":"2.0","id":true,"method":"ping"}', -32600),
        (b'{"jsonrpc":"2.0","id":1,"method":"nope"}', -32601),
        (b'{"jsonrpc":"2.0","id":1,"method":"resources/list"}', -32601),
        (b'{"jsonrpc":"2.0","id":1,"method":"ping","params":[1]}', -32602),
        (b'{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"no_existe","arguments":{}}}', -32602),
        (b'{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"arguments":{}}}', -32602),
        (b'{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":5}}', -32602),
        (b'{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"resumen_anio","arguments":[1]}}', -32602),
        (b'{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"resumen_anio","arguments":"x"}}', -32602),
    ],
)
def test_a_bad_request_gets_the_jsonrpc_error_and_never_a_500(mcp: McpApi, body: bytes, code: int) -> None:
    response = mcp.post(body, mcp.token(mcp.cast.alicia))
    assert response.status_code == 200
    assert response.json()["error"]["code"] == code and "result" not in response.json()
    assert_no_store(response)


def test_the_error_message_never_echoes_what_the_client_sent(mcp: McpApi) -> None:
    mark = "marca-unica-4417"
    response = mcp.post(
        {"jsonrpc": "2.0", "id": 1, "method": mark, "params": {"name": mark}}, mcp.token(mcp.cast.alicia)
    )
    assert mark not in response.text
    bad_tool = mcp.rpc("tools/call", {"name": mark, "arguments": {}}, mcp.token(mcp.cast.alicia))
    assert mark not in bad_tool.text


def test_the_route_does_not_exist_without_configuration(jwks_client: FakeJwksClient) -> None:
    with TestClient(
        build_app(jwks_client, mcp_public_url=None, mcp_token_secret=None, mcp_token_secret_previous=None)
    ) as client:
        response = client.post("/mcp", content=b"{}", headers={"Content-Type": "application/json"})
    assert response.status_code == 404 and response.headers["cache-control"] == NO_STORE
