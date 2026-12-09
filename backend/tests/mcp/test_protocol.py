"""SPEC-W-011 hito 4 · El protocolo JSON-RPC de MCP (D-01, D-15, AC-01 y AC-05). Puro: bytes y diccionarios."""

import json
from pathlib import Path
from typing import Any

import pytest

from cuadre.mcp import protocol
from cuadre.mcp.registry import tool_catalog

TOOLS_JSON = Path(__file__).resolve().parents[3] / "contracts" / "mcp" / "v1" / "tools.json"


def raw(**fields: Any) -> bytes:
    return json.dumps({"jsonrpc": "2.0", **fields}).encode()


def error_of(body: bytes) -> protocol.RpcError:
    with pytest.raises(protocol.RpcError) as caught:
        protocol.parse_request(body)
    return caught.value


def test_a_request_with_an_id_is_parsed() -> None:
    request = protocol.parse_request(raw(id=7, method="tools/list", params={"a": 1}))
    assert (request.id, request.method, request.params, request.is_notification) == (7, "tools/list", {"a": 1}, False)


@pytest.mark.parametrize("rid", ["abc", 0, 99999999999])
def test_string_and_integer_ids_are_accepted(rid: Any) -> None:
    assert protocol.parse_request(raw(id=rid, method="ping")).id == rid


def test_a_message_without_id_is_a_notification_and_params_default_to_empty() -> None:
    request = protocol.parse_request(raw(method="notifications/initialized"))
    assert (request.id, request.params, request.is_notification) == (None, {}, True)
    assert protocol.parse_request(raw(id=1, method="ping", params=None)).params == {}


@pytest.mark.parametrize(
    ("body", "code"),
    [
        (b"", protocol.PARSE_ERROR),
        (b"{", protocol.PARSE_ERROR),
        (b"no es json", protocol.PARSE_ERROR),
        (b"\xff\xfe", protocol.PARSE_ERROR),
        (b"[" * 50000, protocol.PARSE_ERROR),
        (b"[]", protocol.INVALID_REQUEST),
        (b'[{"jsonrpc":"2.0","id":1,"method":"ping"}]', protocol.INVALID_REQUEST),
        (b"1", protocol.INVALID_REQUEST),
        (b'"x"', protocol.INVALID_REQUEST),
        (b"null", protocol.INVALID_REQUEST),
        (json.dumps({"id": 1, "method": "ping"}).encode(), protocol.INVALID_REQUEST),
        (json.dumps({"jsonrpc": "1.0", "id": 1, "method": "ping"}).encode(), protocol.INVALID_REQUEST),
        (raw(id=1), protocol.INVALID_REQUEST),
        (raw(id=1, method=""), protocol.INVALID_REQUEST),
        (raw(id=1, method=5), protocol.INVALID_REQUEST),
        (raw(id=True, method="ping"), protocol.INVALID_REQUEST),
        (raw(id=1.5, method="ping"), protocol.INVALID_REQUEST),
        (raw(id=None, method="ping"), protocol.INVALID_REQUEST),
        (raw(id=[1], method="ping"), protocol.INVALID_REQUEST),
        (raw(id=1, method="ping", params=[1]), protocol.INVALID_PARAMS),
        (raw(id=1, method="ping", params="x"), protocol.INVALID_PARAMS),
    ],
)
def test_a_bad_request_gets_the_right_error_code(body: bytes, code: int) -> None:
    assert error_of(body).code == code


def test_an_error_keeps_the_request_id_only_when_it_could_be_read_and_never_echoes_the_body() -> None:
    assert error_of(raw(id=9, method="ping", params=[1])).request_id == 9
    assert error_of(b"{").request_id is None
    secret = "dato-que-no-debe-volver"
    assert secret not in error_of(raw(id=1, method=secret, params=[secret])).message


def test_responses_have_the_jsonrpc_shape() -> None:
    assert protocol.ok(3, {"a": 1}) == {"jsonrpc": "2.0", "id": 3, "result": {"a": 1}}
    assert protocol.fail(None, -32700, "x") == {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "x"}}


def test_a_tool_result_carries_the_json_as_text_and_as_structured_content() -> None:
    output = {"anio": 2026, "total": 1572000, "nombre": "Café Liebre S.L."}
    result = protocol.tool_ok(output)
    assert result["isError"] is False and result["structuredContent"] == output
    (block,) = result["content"]
    assert block["type"] == "text" and json.loads(block["text"]) == output
    assert "Café" in block["text"]  # sin escapar los acentos: lo lee un modelo


def test_a_tool_error_is_a_tool_error_of_the_contract_in_both_places() -> None:
    result = protocol.tool_failure("invalid_params", "Mes no válido.")
    assert result["isError"] is True
    assert result["structuredContent"] == {"code": "invalid_params", "message": "Mes no válido."}
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]


@pytest.mark.parametrize(
    ("requested", "expected"),
    [
        ("2025-06-18", "2025-06-18"),
        ("2025-03-26", "2025-03-26"),
        ("2024-11-05", "2025-06-18"),
        ("x", "2025-06-18"),
        (None, "2025-06-18"),
        (5, "2025-06-18"),
    ],
)
def test_the_version_is_negotiated_down_to_one_the_server_knows(requested: object, expected: str) -> None:
    assert protocol.negotiate_version(requested) == expected


def test_initialize_announces_tools_without_list_changes_and_no_session() -> None:
    result = protocol.initialize_result("2025-06-18", "1.2.0")
    assert result == {
        "protocolVersion": "2025-06-18",
        "capabilities": {"tools": {"listChanged": False}},
        "serverInfo": {"name": "cuadre-web", "version": "1.2.0"},
    }


def test_the_catalog_is_identical_to_the_contract_tools_json() -> None:
    contract = json.loads(TOOLS_JSON.read_text(encoding="utf-8"))
    assert tool_catalog() == contract["tools"]
    assert [t["name"] for t in tool_catalog()] == [
        "buscar_facturas",
        "resumen_mes",
        "resumen_anio",
        "borrador_trimestre",
        "gastos_por_categoria",
    ]


def test_the_audit_params_keep_only_the_closed_list_with_simple_values() -> None:
    params = protocol.audit_params(
        {
            "tipo": "emitida", "desde": "2026-01-01", "hasta": "2026-03-31", "ambito": "ue", "estado_cobro": "pendiente",
            "limite": 20, "anio": 2026, "mes": 3, "trimestre": 1, "modelo": "303",
            "cliente": "Cliente-Unico-7731", "importe_cents": 1234, "iban": "ES00",
        }
    )  # fmt: skip
    assert params == {
        "tipo": "emitida", "desde": "2026-01-01", "hasta": "2026-03-31", "ambito": "ue", "estado_cobro": "pendiente",
        "limite": 20, "anio": 2026, "mes": 3, "trimestre": 1, "modelo": "303", "tiene_cliente": True,
    }  # fmt: skip
    assert "Cliente-Unico-7731" not in json.dumps(params)


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"cliente": ""},
        {"cliente": None},
        {"anio": None},
        {"anio": True},
        {"anio": 2026.5},
        {"anio": [1]},
        {"tipo": "x" * 33},
        {"tipo": {"a": 1}},
    ],
)
def test_the_audit_params_drop_what_is_not_simple_and_short(arguments: dict[str, Any]) -> None:
    assert protocol.audit_params(arguments) == {}
