"""Servidor MCP de solo lectura: `POST /mcp` (SPEC-W-011 D-01 y D-11, ADR-0013). No es API pública de la web: su esquema es el contrato C3
(`contracts/mcp/v1`), así que no sale en `openapi.json` ni en el cliente generado (ADR-0011).

Sin `MCP_PUBLIC_URL` y secreto (`app.state.mcp_service` es `None`) la ruta no existe (`404`). Es servidor a servidor: cualquier `Origin` es `403`. Todas las
respuestas llevan `Cache-Control: private, no-store`. Ni el token ni el cuerpo se registran.
"""

from fastapi import Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response

from cuadre.core.errors import ProblemError, problem_response, request_id_of
from cuadre.core.routing import new_router
from cuadre.mcp.service import MAX_BODY_BYTES, McpService

router = new_router(tags=["mcp"])

NO_STORE = {"Cache-Control": "private, no-store"}
_BEARER = "bearer "


def _problem(request: Request, error: ProblemError) -> JSONResponse:
    return problem_response(
        error.status,
        error.code,
        error.title,
        error.detail,
        request_id=request_id_of(request),
        headers={**error.headers, **NO_STORE},
        extra=error.extra,
    )


def _bearer(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    return header[len(_BEARER) :].strip() if header.lower().startswith(_BEARER) else None


async def _read_body(request: Request) -> bytes:
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        raise _too_large()
    size = 0
    chunks: list[bytes] = []
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BODY_BYTES:
            raise _too_large()
        chunks.append(chunk)
    return b"".join(chunks)


def _too_large() -> ProblemError:
    return ProblemError(413, "payload_too_large", "Petición demasiado grande", "El cuerpo supera los 64 KB.")


@router.post("/mcp", operation_id="post_mcp", include_in_schema=False)
async def post_mcp(request: Request) -> Response:
    service: McpService | None = request.app.state.mcp_service
    if service is None:
        return _problem(request, ProblemError(404, "not_found", "No encontrado", "El recurso no existe."))
    try:
        if "origin" in request.headers:
            raise ProblemError(
                403, "forbidden", "Acceso denegado", "Esta ruta no admite peticiones desde un navegador."
            )
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            raise ProblemError(
                415, "unsupported_media_type", "Tipo no admitido", "El cuerpo debe enviarse como application/json."
            )
        claims = service.authenticate(_bearer(request))
        request.state.user_id = str(claims.user_id)  # solo el identificador, para el registro de la petición
        body = await _read_body(request)
        reply = await run_in_threadpool(service.handle, body, claims)
    except ProblemError as error:
        return _problem(request, error)
    if reply.payload is None:
        return Response(status_code=reply.status, headers=NO_STORE)
    return JSONResponse(reply.payload, status_code=reply.status, headers=NO_STORE)


@router.api_route(
    "/mcp", methods=["GET", "PUT", "PATCH", "DELETE"], operation_id="reject_mcp_method", include_in_schema=False
)
async def reject_mcp_method(request: Request) -> Response:
    error = ProblemError(
        405, "method_not_allowed", "Método no permitido", "Esta ruta solo admite POST.", headers={"Allow": "POST"}
    )
    return _problem(request, error)
