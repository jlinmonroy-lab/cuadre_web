"""Reglas puras de C4, la base de conocimiento del chatbot (SPEC-W-015, ADR-0017).

Las comparten `FakeAgentsClient` y `HttpAgentsClient`, de modo que ante la misma respuesta del agente hacen lo mismo. Nada de aquí lee la
base de datos ni la configuración: son funciones de sus argumentos.
"""

from typing import Literal

from cuadre.agents.errors import AgentsError, FailureCode
from cuadre_contracts import KnowledgeAck, KnowledgeSnapshot

# Los tres valores de `kb_sync.last_error_code` (migración `20261117100100_knowledge_base.sql`). Son los que ve el administrador.
SyncErrorCode = Literal["agents_unavailable", "agents_rejected", "agents_invalid_response"]

STALE_REVISION_STATUS = 409  # el agente ya tiene aplicada una revisión mayor (contrato 1.2.0)
REJECTED_STATUSES = (
    400,
    413,
    415,
    422,
)  # el agente dice que la petición en sí no vale: instantánea no válida o desmesurada


def check_ack(snapshot: KnowledgeSnapshot, ack: KnowledgeAck) -> None:
    """La respuesta del agente es dato no confiable: debe repetir la revisión y el número de documentos enviados.

    Cualquier otra cosa (una revisión distinta, un número distinto) es una respuesta no válida y no se da por sincronizado nada.
    """
    if ack.revision != snapshot.revision or ack.documents != len(snapshot.documents):
        raise AgentsError(FailureCode.invalid_response, http_status=200)


def is_stale_revision(error: AgentsError) -> bool:
    """El agente rechazó la instantánea porque otra más reciente ya está aplicada (no es un fallo: la superó otra sincronización)."""
    return error.http_status == STALE_REVISION_STATUS


def sync_error_code(error: AgentsError) -> SyncErrorCode:
    """Traduce un fallo del cliente al código que se guarda en `kb_sync.last_error_code`, sin ampliar `FailureCode` (que está atado a `documents`).

    - Respuesta que no cumple el contrato o no coincide con lo enviado → `agents_invalid_response`.
    - El agente rechaza la instantánea (400, 413, 415 o 422): `agents_rejected`.
    - Todo lo demás (red, tiempo, 5xx, 429, credencial): `agents_unavailable`.
    """
    if error.code == FailureCode.invalid_response:
        return "agents_invalid_response"
    if error.http_status in REJECTED_STATUSES:
        return "agents_rejected"
    return "agents_unavailable"
