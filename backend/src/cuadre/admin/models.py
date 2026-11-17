"""Modelos de la API de administración (SPEC-W-015 §5.3). Solo metadatos de cuenta y documentos de la base de conocimiento: nunca un dato financiero (D3)."""

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Role = Literal["usuario", "gestor", "admin"]
AccountStatus = Literal["active", "suspended"]
KbKind = Literal["app_help", "official"]
KbStatus = Literal["draft", "published", "retired"]
SyncErrorCode = Literal["agents_unavailable", "agents_rejected", "agents_invalid_response"]


# --- Cuentas ------------------------------------------------------------------------------------------------------------------------


class Account(BaseModel):
    """Los metadatos de una cuenta: lo único de una persona que ve el administrador."""

    id: UUID
    email: str
    display_name: str
    role: Role
    status: AccountStatus
    created_at: datetime


class AccountPage(BaseModel):
    items: list[Account]
    next_cursor: str | None = Field(description="Cursor opaco de la página siguiente; `null` en la última")


class RoleInput(BaseModel):
    role: Role


class StatusInput(BaseModel):
    status: AccountStatus


class AccountActivityEntry(BaseModel):
    """Un evento de categoría `account`: quién hizo qué sobre quién y cuándo. Los metadatos nunca llevan el texto de un documento."""

    id: int
    occurred_at: datetime
    action: str = Field(
        description="`account.role_changed|status_changed|created`, `kb.document_saved|published|retired|discarded` o `kb.synced`"
    )
    actor_email: str | None = Field(description="Correo de quien actuó; vacío si no hay actor (el alta de una cuenta)")
    actor_role: Role | None
    target_email: str | None = Field(
        description="Correo de la cuenta afectada; vacío en los eventos de la base de conocimiento"
    )
    entity_type: str | None
    entity_id: str | None
    metadata: dict[str, Any]


class AccountActivityPage(BaseModel):
    items: list[AccountActivityEntry]
    next_cursor: str | None


# --- Base de conocimiento -----------------------------------------------------------------------------------------------------------


class KbDocumentInput(BaseModel):
    """Los campos de §5.1. Cada uno admite cualquier valor o ninguno: lo que no sea un texto válido lo señalan las reglas puras (D-13), campo a
    campo y todos juntos, y no un 422 genérico de la API."""

    model_config = ConfigDict(extra="ignore")

    kind: Any = Field(default=None, description="`app_help` o `official`")
    title: Any = Field(default=None, description="De 1 a 200 caracteres, en una sola línea")
    body: Any = Field(default=None, description="Texto plano, hasta 50.000 caracteres")
    publisher: Any = Field(default=None, description="Organismo; solo en `official`")
    url: Any = Field(default=None, description="Enlace https; solo en `official`")
    valid_as_of: Any = Field(default=None, description="Fecha de vigencia AAAA-MM-DD; obligatoria en `official`")


class KbDocumentSummary(BaseModel):
    """Un documento sin su texto, para la lista."""

    id: UUID
    document_key: UUID = Field(description="Identifica el documento a lo largo de sus versiones")
    version: int
    kind: KbKind
    title: str
    publisher: str | None
    valid_as_of: date | None
    status: KbStatus
    updated_at: datetime


class KbDocument(KbDocumentSummary):
    """El documento completo, con su texto."""

    url: str | None
    body: str
    created_at: datetime
    published_at: datetime | None
    retired_at: datetime | None


class KbSync(BaseModel):
    """Si el agente tiene la última revisión de la base de conocimiento."""

    revision: int = Field(description="Última revisión publicada o retirada en la web")
    synced_revision: int = Field(description="Última revisión que aceptó el agente")
    synced_at: datetime | None
    last_error_code: SyncErrorCode | None = Field(
        description="Por qué falló la última sincronización; `null` si no hay fallo pendiente"
    )
    status: Literal["synced", "pending"]


class KbPublishResult(BaseModel):
    """Un cambio de publicación y cómo quedó su sincronización. Un fallo del agente no es un error: la publicación se mantiene y `sync.status` es `pending`."""

    document: KbDocument
    sync: KbSync
