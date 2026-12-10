"""JSON-RPC 2.0 de MCP, solo lo que usa el servidor (SPEC-W-011 D-01 y D-15). Código puro: bytes y diccionarios, sin base de datos, red ni reloj.

Sin sesión, sin lotes y sin SSE: cada `POST /mcp` es una petición independiente. Una petición con `id` recibe una respuesta; una notificación (sin `id`)
se acepta y no recibe cuerpo. Los errores de herramienta no son errores JSON-RPC: van dentro del resultado con `isError: true` para que el modelo pueda
corregirse (D-15).
"""

import json
from dataclasses import dataclass
from typing import Any

SUPPORTED_VERSIONS = ("2025-06-18", "2025-03-26")  # la primera es la que se ofrece si el cliente pide otra (P-03)
SERVER_NAME = "cuadre-web"

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602

AUDIT_PARAM_KEYS = ("tipo", "desde", "hasta", "ambito", "estado_cobro", "limite", "anio", "mes", "trimestre", "modelo")
AUDIT_STRING_MAX = 32


class RpcError(Exception):
    """Error JSON-RPC (no de herramienta). `request_id` es el de la petición si se pudo leer, y `None` si no."""

    def __init__(self, code: int, message: str, request_id: str | int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.request_id = request_id


@dataclass(frozen=True)
class RpcRequest:
    id: str | int | None
    method: str
    params: dict[str, Any]
    is_notification: bool


def parse_request(body: bytes) -> RpcRequest:
    """Lee una petición JSON-RPC. Lanza `RpcError` con el código que toca; nunca repite el contenido recibido."""
    try:
        raw = json.loads(body)
    except (ValueError, RecursionError):
        raise RpcError(PARSE_ERROR, "El cuerpo no es JSON válido.") from None
    if isinstance(raw, list):
        raise RpcError(INVALID_REQUEST, "Los lotes no están admitidos: envía una petición por llamada.")
    if not isinstance(raw, dict) or raw.get("jsonrpc") != "2.0":
        raise RpcError(INVALID_REQUEST, "La petición no es un objeto JSON-RPC 2.0.")

    notification = "id" not in raw
    request_id = raw.get("id")
    if not notification and (isinstance(request_id, bool) or not isinstance(request_id, str | int)):
        raise RpcError(INVALID_REQUEST, "El `id` debe ser una cadena o un entero.")
    method = raw.get("method")
    if not isinstance(method, str) or not method:
        raise RpcError(INVALID_REQUEST, "Falta el `method`.", None if notification else request_id)
    params = raw.get("params", {})
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise RpcError(INVALID_PARAMS, "Los `params` deben ser un objeto.", None if notification else request_id)
    return RpcRequest(None if notification else request_id, method, params, notification)


def ok(request_id: str | int | None, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def fail(request_id: str | int | None, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def tool_ok(output: dict[str, Any]) -> dict[str, Any]:
    """Resultado de una herramienta correcta: el JSON como texto y como `structuredContent` (D-15)."""
    return {"content": [{"type": "text", "text": _dump(output)}], "structuredContent": output, "isError": False}


def tool_failure(code: str, message: str) -> dict[str, Any]:
    """Resultado de una herramienta con error: un `ToolError` del contrato en ambos sitios (D-15)."""
    error = {"code": code, "message": message}
    return {"content": [{"type": "text", "text": _dump(error)}], "structuredContent": error, "isError": True}


def negotiate_version(requested: object) -> str:
    return requested if isinstance(requested, str) and requested in SUPPORTED_VERSIONS else SUPPORTED_VERSIONS[0]


def initialize_result(version: str, contract_version: str) -> dict[str, Any]:
    return {
        "protocolVersion": version,
        "capabilities": {"tools": {"listChanged": False}},
        "serverInfo": {"name": SERVER_NAME, "version": contract_version},
    }


def audit_params(arguments: dict[str, Any]) -> dict[str, Any]:
    """Los parámetros que se anotan en la auditoría (D-10): solo claves de una lista cerrada con valores simples.

    El texto de `cliente` nunca se guarda: solo si lo había (`tiene_cliente`). Todo lo demás se descarta.
    """
    kept: dict[str, Any] = {}
    for key in AUDIT_PARAM_KEYS:
        value = arguments.get(key)
        if isinstance(value, bool) or value is None:
            continue
        if isinstance(value, int) or (isinstance(value, str) and len(value) <= AUDIT_STRING_MAX):
            kept[key] = value
    if arguments.get("cliente"):
        kept["tiene_cliente"] = True
    return kept


def _dump(value: dict[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
