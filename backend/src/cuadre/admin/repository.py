"""SQL de la administración (SQL explícito, sin ORM; ADR-0003). Toda escritura pasa por las funciones `app.*` de la base de datos.

Las funciones reciben una conexión que ya lleva la identidad del administrador (`user_transaction`): la RLS limita lo que lee. `translate_db_error`
traduce los errores con código estable de las funciones; lo que no se reconoce se propaga y la API lo responde como un 500 sin detalles
(`invalid_sync_revision` e `invalid_sync_error` son errores de construcción, D-12).
"""

from datetime import date
from typing import Any
from uuid import UUID

import psycopg
from psycopg import Connection
from psycopg.rows import DictRow
from psycopg.types.json import Jsonb

from cuadre.admin import errors
from cuadre.admin.cursor import Position
from cuadre.admin.kb_rules import FIELDS, MESSAGES
from cuadre.admin.types import FieldError, KbValues
from cuadre.core.errors import ProblemError, forbidden

ACCOUNT_COLUMNS = "id, email, display_name, role::text AS role, status::text AS status, created_at"
KB_SUMMARY_COLUMNS = "id, document_key, version, kind, title, publisher, valid_as_of, status, updated_at"
KB_COLUMNS = f"{KB_SUMMARY_COLUMNS}, url, body, created_at, published_at, retired_at"

_PLAIN = {
    "cannot_modify_self": errors.cannot_modify_self,
    "target_not_found": errors.target_not_found,
    "last_admin": errors.last_admin,
    "kb_not_found": errors.kb_not_found,
    "kb_wrong_state": errors.kb_wrong_state,
    "kb_limit_reached": errors.kb_limit_reached,
}


def translate_db_error(exc: psycopg.Error) -> ProblemError | None:
    """Errores con código estable de las funciones `app.*` -> problem+json. `None` si no es uno de ellos (se propaga: 500)."""
    if exc.sqlstate == "42501":
        return forbidden()
    if exc.sqlstate != "P0001":
        return None
    code = exc.diag.message_primary or ""
    if code == "invalid_kb_document":
        # La base dice el primer campo que falla en el `DETAIL`; `values` es un cuerpo que no es un objeto. Un campo desconocido no se inventa.
        field = (exc.diag.message_detail or "").strip()
        if field in FIELDS:
            return errors.invalid_kb_document([FieldError(field, MESSAGES[field])])
        if field == "values":
            return errors.invalid_kb_document([FieldError("values", "El documento no tiene la forma esperada.")])
        return None
    factory = _PLAIN.get(code)
    return factory() if factory is not None else None


# --- Cuentas ------------------------------------------------------------------------------------------------------------------------


def list_accounts(
    conn: Connection[DictRow],
    *,
    role: str | None,
    status: str | None,
    pattern: str | None,
    after: Position | None,
    limit: int,
) -> list[DictRow]:
    """Las cuentas, la más reciente primero. `pattern` ya viene escapado (`cuadre.admin.search`) y va como parámetro ligado."""
    created, account_id = after if after is not None else (None, None)
    return conn.execute(
        f"SELECT {ACCOUNT_COLUMNS} FROM public.profiles "  # noqa: S608
        "WHERE (%(role)s::text IS NULL OR role::text = %(role)s::text) "
        "AND (%(status)s::text IS NULL OR status::text = %(status)s::text) "
        "AND (%(pattern)s::text IS NULL OR email ILIKE %(pattern)s::text ESCAPE '\\') "
        "AND (%(created)s::timestamptz IS NULL OR (created_at, id) < (%(created)s::timestamptz, %(id)s::uuid)) "
        "ORDER BY created_at DESC, id DESC LIMIT %(limit)s",
        {"role": role, "status": status, "pattern": pattern, "created": created, "id": account_id, "limit": limit},
    ).fetchall()


def get_account(conn: Connection[DictRow], account_id: UUID) -> DictRow | None:
    return conn.execute(f"SELECT {ACCOUNT_COLUMNS} FROM public.profiles WHERE id = %s", (account_id,)).fetchone()  # noqa: S608


def set_role(conn: Connection[DictRow], target: UUID, role: str) -> None:
    conn.execute("SELECT app.admin_set_role(%s, %s::public.user_role)", (target, role))


def set_status(conn: Connection[DictRow], target: UUID, status: str) -> None:
    conn.execute("SELECT app.admin_set_status(%s, %s::public.account_status)", (target, status))


def list_activity(conn: Connection[DictRow], *, after: int | None, limit: int) -> list[DictRow]:
    """Los eventos de categoría `account` (los que la política deja leer al administrador), el más reciente primero."""
    return conn.execute(
        "SELECT l.id, l.occurred_at, l.action, l.actor_role::text AS actor_role, a.email AS actor_email, t.email AS target_email, "
        "l.entity_type, l.entity_id, l.metadata "
        "FROM public.activity_log l "
        "LEFT JOIN public.profiles a ON a.id = l.actor_id "
        "LEFT JOIN public.profiles t ON t.id = l.owner_id "
        "WHERE l.category = 'account' AND (%(after)s::bigint IS NULL OR l.id < %(after)s::bigint) "
        "ORDER BY l.id DESC LIMIT %(limit)s",
        {"after": after, "limit": limit},
    ).fetchall()


# --- Base de conocimiento -----------------------------------------------------------------------------------------------------------


def list_kb_documents(conn: Connection[DictRow], *, status: str | None, limit: int) -> list[DictRow]:
    """Los documentos más recientes, sin el texto (D-15)."""
    return conn.execute(
        f"SELECT {KB_SUMMARY_COLUMNS} FROM public.kb_documents "  # noqa: S608
        "WHERE (%(status)s::text IS NULL OR status = %(status)s::text) "
        "ORDER BY updated_at DESC, id DESC LIMIT %(limit)s",
        {"status": status, "limit": limit},
    ).fetchall()


def get_kb_document(conn: Connection[DictRow], doc_id: UUID) -> DictRow | None:
    return conn.execute(f"SELECT {KB_COLUMNS} FROM public.kb_documents WHERE id = %s", (doc_id,)).fetchone()  # noqa: S608


def _payload(values: KbValues) -> dict[str, Any]:
    iso: date | None = values.valid_as_of
    return {
        "kind": values.kind,
        "title": values.title,
        "body": values.body,
        "publisher": values.publisher,
        "url": values.url,
        "valid_as_of": iso.isoformat() if iso is not None else None,
    }


def save_draft(conn: Connection[DictRow], doc_id: UUID | None, values: KbValues) -> UUID:
    row = conn.execute("SELECT app.kb_save_draft(%s::uuid, %s) AS id", (doc_id, Jsonb(_payload(values)))).fetchone()
    assert row is not None
    return row["id"]


def new_version(conn: Connection[DictRow], document_key: UUID) -> UUID:
    row = conn.execute("SELECT app.kb_new_version(%s) AS id", (document_key,)).fetchone()
    assert row is not None
    return row["id"]


def discard_draft(conn: Connection[DictRow], doc_id: UUID) -> None:
    conn.execute("SELECT app.kb_discard_draft(%s)", (doc_id,))


def publish(conn: Connection[DictRow], doc_id: UUID) -> int:
    """Publica el borrador y devuelve la revisión nueva."""
    row = conn.execute("SELECT app.kb_publish(%s) AS revision", (doc_id,)).fetchone()
    assert row is not None
    return row["revision"]


def retire(conn: Connection[DictRow], doc_id: UUID) -> int:
    """Retira el documento publicado y devuelve la revisión nueva."""
    row = conn.execute("SELECT app.kb_retire(%s) AS revision", (doc_id,)).fetchone()
    assert row is not None
    return row["revision"]


def get_sync(conn: Connection[DictRow]) -> DictRow:
    row = conn.execute(
        "SELECT revision, synced_revision, synced_at, last_error_code FROM public.kb_sync WHERE id"
    ).fetchone()
    assert row is not None, "kb_sync siempre tiene su fila única"
    return row


def published_documents(conn: Connection[DictRow]) -> list[DictRow]:
    """Lo publicado, con el texto: es lo que se envía al agente. Se lee DESPUÉS de la revisión (`get_sync`): si una publicación se confirma entre
    las dos lecturas, el contenido es más nuevo que su revisión y la siguiente sincronización lo corrige; al revés, la etiqueta mentiría."""
    return conn.execute(
        "SELECT document_key, version, kind, title, publisher, url, valid_as_of, body FROM public.kb_documents "
        "WHERE status = 'published' ORDER BY document_key"
    ).fetchall()


def mark_synced(conn: Connection[DictRow], revision: int, error_code: str | None) -> None:
    conn.execute("SELECT app.kb_mark_synced(%s::bigint, %s::text)", (revision, error_code))
