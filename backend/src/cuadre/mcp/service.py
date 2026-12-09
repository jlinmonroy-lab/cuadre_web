"""El servidor MCP de solo lectura: orquesta una llamada de principio a fin (SPEC-W-011 D-01, D-03, D-05, D-10 y D-15).

Cada `POST /mcp` es independiente (ADR-0016): verifica el token, abre **una** transacción `READ ONLY` con la identidad del `sub`, **relee el rol** de la base de
datos (solo un `usuario` activo pasa; una cuenta degradada o suspendida con un token aún vivo recibe `403`), despacha el método y, si era una herramienta,
anota la lectura en una transacción **aparte** (la de lectura no puede escribir) antes de devolver nada. Si la auditoría falla, la herramienta responde `internal`
sin datos: falla cerrado. Ni el token ni los parámetros con texto libre se escriben en un registro.
"""

import logging
import time
from collections.abc import Mapping
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from typing import Any

from psycopg import Connection
from psycopg.rows import DictRow
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, ValidationError

from cuadre.core.clock import Clock
from cuadre.core.errors import ProblemError
from cuadre.db import user_transaction
from cuadre.mcp import protocol, repository
from cuadre.mcp.config import McpConfig
from cuadre.mcp.errors import InvalidMcpToken, ToolFailure
from cuadre.mcp.registry import HANDLERS, ToolHandler, tool_catalog, tool_spec
from cuadre.mcp.token import McpClaims, verify_token

logger = logging.getLogger("cuadre.mcp")

MAX_BODY_BYTES = 64 * 1024
MAX_AUDIT_MS = 600_000
INTERNAL_MESSAGE = "No se ha podido completar la consulta. Inténtalo de nuevo."
UNAVAILABLE_MESSAGE = "Esta herramienta no está disponible todavía."


def _contract_version() -> str:
    try:
        return version("cuadre-contracts")
    except PackageNotFoundError:  # pragma: no cover - el paquete es una dependencia
        return "unknown"


def unauthorized() -> ProblemError:
    return ProblemError(
        401,
        "unauthorized",
        "No autorizado",
        "El token del agente no es válido o ha caducado.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def forbidden() -> ProblemError:
    return ProblemError(403, "forbidden", "Acceso denegado", "Esta cuenta no puede usar las herramientas de datos.")


@dataclass(frozen=True)
class McpReply:
    """Qué responder: `202` sin cuerpo para una notificación, `200` con el JSON-RPC en el resto."""

    status: int
    payload: dict[str, Any] | None


@dataclass(frozen=True)
class _Audit:
    tool: str
    params: dict[str, Any]
    ok: bool
    duration_ms: int


class McpService:
    def __init__(
        self,
        pool: ConnectionPool[Connection[DictRow]],
        config: McpConfig,
        clock: Clock,
        handlers: Mapping[str, ToolHandler] | None = None,
    ) -> None:
        self._pool = pool
        self._config = config
        self._clock = clock
        self._handlers = HANDLERS if handlers is None else handlers
        self._contract_version = _contract_version()

    # --- Punto de entrada ---------------------------------------------------------------------------------------------------

    def authenticate(self, bearer: str | None) -> McpClaims:
        """Verifica el token. Cualquier fallo es `401` sin explicar el motivo (el código corto va al registro, nunca el token)."""
        if not bearer:
            raise unauthorized()
        try:
            return verify_token(bearer, self._config.secrets, self._clock.now())
        except InvalidMcpToken as error:
            logger.info("mcp_token_rejected", extra={"reason": error.reason})
            raise unauthorized() from None

    def handle(self, body: bytes, claims: McpClaims) -> McpReply:
        audit: _Audit | None = None
        with user_transaction(self._pool, claims.user_id, read_only=True) as conn:
            if repository.current_role(conn) != "usuario":
                raise forbidden()
            reply, audit = self._dispatch(conn, body)
        if audit is not None and not self._record(claims, audit):
            reply = McpReply(
                200, protocol.ok(self._request_id(reply), protocol.tool_failure("internal", INTERNAL_MESSAGE))
            )
        return reply

    # --- Despacho -----------------------------------------------------------------------------------------------------------

    def _dispatch(self, conn: Connection[DictRow], body: bytes) -> tuple[McpReply, _Audit | None]:
        try:
            request = protocol.parse_request(body)
        except protocol.RpcError as error:
            return McpReply(200, protocol.fail(error.request_id, error.code, error.message)), None
        if request.is_notification:
            return McpReply(202, None), None

        if request.method == "initialize":
            result = protocol.initialize_result(
                protocol.negotiate_version(request.params.get("protocolVersion")), self._contract_version
            )
            return McpReply(200, protocol.ok(request.id, result)), None
        if request.method == "ping":
            return McpReply(200, protocol.ok(request.id, {})), None
        if request.method == "tools/list":
            return McpReply(200, protocol.ok(request.id, {"tools": tool_catalog()})), None
        if request.method == "tools/call":
            return self._call_tool(conn, request)
        return McpReply(200, protocol.fail(request.id, protocol.METHOD_NOT_FOUND, "Método desconocido.")), None

    def _call_tool(self, conn: Connection[DictRow], request: protocol.RpcRequest) -> tuple[McpReply, _Audit | None]:
        name = request.params.get("name")
        spec = tool_spec(name) if isinstance(name, str) else None
        if spec is None:
            return McpReply(200, protocol.fail(request.id, protocol.INVALID_PARAMS, "Herramienta desconocida.")), None
        arguments = request.params.get("arguments")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            return McpReply(
                200, protocol.fail(request.id, protocol.INVALID_PARAMS, "`arguments` debe ser un objeto.")
            ), None

        started = time.perf_counter_ns()
        params: dict[str, Any] = {}
        try:
            result = self._execute(conn, name, spec.input_model, spec.output_model, arguments)
            ok = True
            params = protocol.audit_params(result.params)
            payload = protocol.tool_ok(result.output)
        except ToolFailure as failure:
            ok = False
            params = protocol.audit_params(_loose(arguments))
            payload = protocol.tool_failure(failure.code, failure.message)
        except Exception as error:  # noqa: BLE001 - nada inesperado sale como traza ni como 500 (AC-17)
            ok = False
            params = protocol.audit_params(_loose(arguments))
            logger.error("mcp_tool_error", extra={"tool": name, "exc_type": type(error).__name__})
            payload = protocol.tool_failure("internal", INTERNAL_MESSAGE)
        elapsed = min((time.perf_counter_ns() - started) // 1_000_000, MAX_AUDIT_MS)
        return McpReply(200, protocol.ok(request.id, payload)), _Audit(name, params, ok, int(elapsed))

    def _execute(
        self,
        conn: Connection[DictRow],
        name: str,
        input_model: type[BaseModel],
        output_model: type[BaseModel],
        arguments: dict[str, Any],
    ) -> "_Executed":
        try:
            validated = input_model.model_validate(arguments)
        except ValidationError as error:
            raise ToolFailure("invalid_params", _invalid_message(error)) from None
        handler = self._handlers.get(name)
        if handler is None:
            raise ToolFailure("internal", UNAVAILABLE_MESSAGE)
        raw = handler(conn, validated)
        data = raw.model_dump(mode="python") if isinstance(raw, BaseModel) else dict(raw)
        output = output_model.model_validate(data).model_dump(mode="json")  # la salida se valida antes de responder
        return _Executed(validated.model_dump(mode="json", exclude_none=True), output)

    # --- Auditoría ----------------------------------------------------------------------------------------------------------

    def _record(self, claims: McpClaims, audit: _Audit) -> bool:
        """Anota la lectura en una transacción corta aparte. `False` si falla: la llamada responde `internal` sin datos (D-10)."""
        try:
            with user_transaction(self._pool, claims.user_id) as conn:
                repository.log_agent_read(
                    conn, audit.tool, audit.params, claims.conversation_id, audit.duration_ms, audit.ok
                )
        except Exception as error:  # noqa: BLE001 - falla cerrado: sin auditoría no se entrega nada
            logger.error("mcp_audit_failed", extra={"tool": audit.tool, "exc_type": type(error).__name__})
            return False
        logger.info(
            "mcp_call",
            extra={
                "tool": audit.tool,
                "ok": audit.ok,
                "duration_ms": audit.duration_ms,
                "user_id": str(claims.user_id),
            },
        )
        return True

    @staticmethod
    def _request_id(reply: McpReply) -> str | int | None:
        return None if reply.payload is None else reply.payload.get("id")


@dataclass(frozen=True)
class _Executed:
    params: dict[str, Any]
    output: dict[str, Any]


def _loose(arguments: dict[str, Any]) -> dict[str, Any]:
    """Los argumentos como los mandó el cliente, para la auditoría de una llamada que falló: solo los que `audit_params` conserva."""
    return {key: arguments.get(key) for key in (*protocol.AUDIT_PARAM_KEYS, "cliente") if key in arguments}


def _invalid_message(error: ValidationError) -> str:
    """Nombra los campos que fallan y nunca los valores recibidos."""
    fields = sorted({str(item["loc"][0]) for item in error.errors() if item["loc"]})
    if not fields:
        return "La combinación de parámetros no es válida. Revisa los valores indicados."
    names = ", ".join(f"«{field}»" for field in fields)
    return f"Parámetros no válidos o fuera de rango: {names}. Revisa el tipo y el rango de cada uno."


__all__ = ["MAX_BODY_BYTES", "McpReply", "McpService", "forbidden", "unauthorized"]
