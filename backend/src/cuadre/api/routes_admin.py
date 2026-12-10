"""Administración: cuentas, roles y base de conocimiento del chatbot (SPEC-W-015 §5.3). Solo el rol `admin`.

El administrador **no ve ningún dato financiero** (D3): las cuentas se listan con sus metadatos y la actividad es la de categoría `account`. Todo cambio es
una función `app.*` de la base de datos, que deja su rastro en `activity_log` en la misma transacción. Un fallo del agente al sincronizar la base de
conocimiento no es un error HTTP: la publicación se mantiene y la respuesta dice `pending` (D-14). `Cache-Control: private, no-store` en todas.
"""

import uuid
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Query, Request, Response

from cuadre.admin.limits import SEARCH_MAX
from cuadre.admin.models import (
    Account,
    AccountActivityPage,
    AccountPage,
    AccountStatus,
    KbDocument,
    KbDocumentInput,
    KbDocumentSummary,
    KbPublishResult,
    KbStatus,
    KbSync,
    Role,
    RoleInput,
    StatusInput,
)
from cuadre.admin.service import AdminService
from cuadre.agents import AgentsClient
from cuadre.core.auth import CurrentUser, require_role_detached
from cuadre.core.clock import Clock
from cuadre.core.errors import ProblemDetails, request_id_of
from cuadre.core.routing import new_router

router = new_router(tags=["admin"])

Admin = Annotated[CurrentUser, Depends(require_role_detached("admin"))]


def get_admin_service(request: Request) -> AdminService:
    state = request.app.state
    agents: AgentsClient = state.agents_client
    clock: Clock = state.clock
    return AdminService(state.db_pool, agents, clock)


Service = Annotated[AdminService, Depends(get_admin_service)]


def request_id(request: Request) -> str:
    """El identificador de la petición (ya validado por el middleware) viaja al agente como `X-Request-Id`."""
    return request_id_of(request) or uuid.uuid4().hex


RequestId = Annotated[str, Depends(request_id)]


def problems(*statuses: int) -> dict[int | str, dict[str, object]]:
    texts = {
        401: "Sin sesión, o sesión inválida o caducada",
        403: "La cuenta no es de administrador, está suspendida o dejó de serlo",
        404: "La cuenta o el documento no existe",
        409: "Una cuenta no puede modificarse a sí misma, o el documento no está en el estado que esta acción necesita",
        422: "Documento no válido (con los campos), tope de documentos publicados o cursor no válido",
    }
    return {status: {"model": ProblemDetails, "description": texts[status]} for status in statuses}


def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"


# --- Cuentas ------------------------------------------------------------------------------------------------------------------------


@router.get(
    "/api/admin/accounts",
    operation_id="list_accounts",
    response_model=AccountPage,
    summary="Las cuentas, la más reciente primero (solo metadatos: ningún dato financiero)",
    responses=problems(401, 403, 422),
)
def list_accounts(
    user: Admin,
    service: Service,
    response: Response,
    role: Annotated[Role | None, Query(description="Solo las cuentas de este rol")] = None,
    status: Annotated[AccountStatus | None, Query(description="Solo las cuentas en este estado")] = None,
    q: Annotated[
        str | None,
        Query(max_length=SEARCH_MAX, description="Trozo del correo; los caracteres especiales son literales"),
    ] = None,
    cursor: Annotated[str | None, Query(max_length=200, description="`next_cursor` de la página anterior")] = None,
) -> AccountPage:
    no_store(response)
    return service.list_accounts(user, role=role, status=status, query=q, page=cursor)


@router.post(
    "/api/admin/accounts/{account_id}/role",
    operation_id="set_account_role",
    response_model=Account,
    summary="Cambiar el rol de una cuenta (nunca la propia)",
    responses=problems(401, 403, 404, 409),
)
def set_account_role(account_id: UUID, body: RoleInput, user: Admin, service: Service, response: Response) -> Account:
    no_store(response)
    return service.set_role(user, account_id, body.role)


@router.post(
    "/api/admin/accounts/{account_id}/status",
    operation_id="set_account_status",
    response_model=Account,
    summary="Suspender o reactivar una cuenta (nunca la propia)",
    responses=problems(401, 403, 404, 409),
)
def set_account_status(
    account_id: UUID, body: StatusInput, user: Admin, service: Service, response: Response
) -> Account:
    no_store(response)
    return service.set_status(user, account_id, body.status)


@router.get(
    "/api/admin/activity",
    operation_id="list_account_activity",
    response_model=AccountActivityPage,
    summary="Los últimos cambios de cuentas y de la base de conocimiento (actividad de categoría `account`)",
    responses=problems(401, 403, 422),
)
def list_account_activity(
    user: Admin,
    service: Service,
    response: Response,
    cursor: Annotated[str | None, Query(max_length=40, description="`next_cursor` de la página anterior")] = None,
) -> AccountActivityPage:
    no_store(response)
    return service.list_activity(user, cursor)


# --- Base de conocimiento: documentos ------------------------------------------------------------------------------------------------


@router.get(
    "/api/admin/knowledge",
    operation_id="list_kb_documents",
    response_model=list[KbDocumentSummary],
    summary="Los documentos más recientes (hasta 200), sin su texto",
    responses=problems(401, 403),
)
def list_kb_documents(
    user: Admin,
    service: Service,
    response: Response,
    status: Annotated[KbStatus | None, Query(description="Solo los documentos en este estado")] = None,
) -> list[KbDocumentSummary]:
    no_store(response)
    return service.list_documents(user, status)


@router.get(
    "/api/admin/knowledge-sync",
    operation_id="get_kb_sync",
    response_model=KbSync,
    summary="Si el agente tiene la última revisión de la base de conocimiento",
    responses=problems(401, 403),
)
def get_kb_sync(user: Admin, service: Service, response: Response) -> KbSync:
    no_store(response)
    return service.get_sync(user)


@router.post(
    "/api/admin/knowledge-sync",
    operation_id="sync_knowledge",
    response_model=KbSync,
    summary="Reintentar la sincronización con el agente; un fallo del agente no es un error HTTP",
    responses=problems(401, 403),
)
def sync_kb(user: Admin, service: Service, response: Response, rid: RequestId) -> KbSync:
    no_store(response)
    return service.sync(user, rid)


@router.get(
    "/api/admin/knowledge/{document_id}",
    operation_id="get_kb_document",
    response_model=KbDocument,
    summary="Un documento completo, con su texto",
    responses=problems(401, 403, 404),
)
def get_kb_document(document_id: UUID, user: Admin, service: Service, response: Response) -> KbDocument:
    no_store(response)
    return service.get_document(user, document_id)


@router.post(
    "/api/admin/knowledge",
    operation_id="create_kb_document",
    status_code=201,
    response_model=KbDocument,
    summary="Crear un borrador (versión 1 de un documento nuevo)",
    responses=problems(401, 403, 422),
)
def create_kb_document(body: KbDocumentInput, user: Admin, service: Service, response: Response) -> KbDocument:
    no_store(response)
    return service.create_document(user, body)


@router.put(
    "/api/admin/knowledge/{document_id}",
    operation_id="update_kb_document",
    response_model=KbDocument,
    summary="Guardar los cambios de un borrador (un publicado no se edita: se crea una versión nueva)",
    responses=problems(401, 403, 404, 409, 422),
)
def update_kb_document(
    document_id: UUID, body: KbDocumentInput, user: Admin, service: Service, response: Response
) -> KbDocument:
    no_store(response)
    return service.update_document(user, document_id, body)


@router.post(
    "/api/admin/knowledge/{document_id}/new-version",
    operation_id="create_kb_version",
    status_code=201,
    response_model=KbDocument,
    summary="Crear un borrador a partir de la última versión publicada o retirada",
    responses=problems(401, 403, 404, 409),
)
def create_kb_version(document_id: UUID, user: Admin, service: Service, response: Response) -> KbDocument:
    no_store(response)
    return service.create_version(user, document_id)


@router.post(
    "/api/admin/knowledge/{document_id}/discard",
    operation_id="discard_kb_document",
    status_code=204,
    response_class=Response,
    summary="Descartar un borrador",
    responses=problems(401, 403, 404, 409),
)
def discard_kb_document(document_id: UUID, user: Admin, service: Service) -> Response:
    service.discard_document(user, document_id)
    return Response(status_code=204, headers={"Cache-Control": "private, no-store"})


@router.post(
    "/api/admin/knowledge/{document_id}/publish",
    operation_id="publish_kb_document",
    response_model=KbPublishResult,
    summary="Publicar un borrador (retira la versión publicada anterior) e intentar sincronizar con el agente",
    responses=problems(401, 403, 404, 409, 422),
)
def publish_kb_document(
    document_id: UUID, user: Admin, service: Service, response: Response, rid: RequestId
) -> KbPublishResult:
    no_store(response)
    return service.publish_document(user, document_id, rid)


@router.post(
    "/api/admin/knowledge/{document_id}/retire",
    operation_id="retire_kb_document",
    response_model=KbPublishResult,
    summary="Retirar un documento publicado e intentar sincronizar con el agente",
    responses=problems(401, 403, 404, 409),
)
def retire_kb_document(
    document_id: UUID, user: Admin, service: Service, response: Response, rid: RequestId
) -> KbPublishResult:
    no_store(response)
    return service.retire_document(user, document_id, rid)
