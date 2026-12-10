"""Servicio de la administración (SPEC-W-015 §5.5): cuentas y roles, actividad y base de conocimiento del chatbot.

Cada operación abre una transacción corta con la identidad del administrador (`user_transaction`): la RLS y las funciones `app.*` deciden, este
servicio no repite ninguna regla de acceso. **Una llamada al agente nunca retiene una conexión de la base de datos** (D-14): se lee la instantánea
en una transacción, se suelta la conexión, se llama al agente y se abre otra transacción corta para anotar el resultado (el mismo patrón de la
lectura de facturas). Ningún `AgentsError` sale de aquí: una publicación se mantiene aunque el agente falle y la respuesta dice «pendiente».

No se registra nunca el texto, el título, el organismo ni la URL de un documento: solo códigos, revisiones, cifras y el identificador de la petición.
"""

import logging
import re
import uuid
from collections.abc import Callable
from typing import Literal
from uuid import UUID

import psycopg
from psycopg import Connection
from psycopg.rows import DictRow
from psycopg_pool import ConnectionPool
from pydantic import ValidationError

from cuadre.admin import cursor, errors, repository
from cuadre.admin.kb_rules import MESSAGES, validate_kb_document
from cuadre.admin.kb_state import can, sync_status
from cuadre.admin.limits import ACCOUNTS_PAGE, ACTIVITY_PAGE, KB_LIST_MAX
from cuadre.admin.models import (
    Account,
    AccountActivityEntry,
    AccountActivityPage,
    AccountPage,
    KbDocument,
    KbDocumentInput,
    KbDocumentSummary,
    KbPublishResult,
    KbSync,
)
from cuadre.admin.search import like_pattern
from cuadre.admin.snapshot import build_snapshot
from cuadre.admin.types import FieldError, KbValues, RawKbDocument
from cuadre.agents import AgentsClient, AgentsError, SyncErrorCode, is_stale_revision, sync_error_code
from cuadre.core.auth import CurrentUser
from cuadre.core.clock import Clock, today_in_madrid
from cuadre.db import user_transaction
from cuadre_contracts import KnowledgeDocument, KnowledgeSnapshot

logger = logging.getLogger("cuadre.admin")

_ACTIVITY_CURSOR = re.compile(r"[0-9]{1,18}")

Outcome = Literal["ok", "stale"] | SyncErrorCode


class AdminService:
    def __init__(self, pool: ConnectionPool[Connection[DictRow]], agents: AgentsClient, clock: Clock) -> None:
        self.pool = pool
        self.agents = agents
        self.clock = clock

    def _in_tx[T](self, user: CurrentUser, work: Callable[[Connection[DictRow]], T]) -> T:
        try:
            with user_transaction(self.pool, user.id, user.claims) as conn:
                return work(conn)
        except psycopg.Error as exc:
            problem = repository.translate_db_error(exc)
            if problem is None:
                raise
            raise problem from None

    # --- Cuentas --------------------------------------------------------------------------------------------------------------------

    def list_accounts(
        self, user: CurrentUser, *, role: str | None, status: str | None, query: str | None, page: str | None
    ) -> AccountPage:
        after = cursor.decode(page) if page is not None else None
        pattern = like_pattern(query)
        rows = self._in_tx(
            user,
            lambda conn: repository.list_accounts(
                conn, role=role, status=status, pattern=pattern, after=after, limit=ACCOUNTS_PAGE + 1
            ),
        )
        shown = rows[:ACCOUNTS_PAGE]
        return AccountPage(
            items=[Account(**row) for row in shown],
            next_cursor=cursor.encode((shown[-1]["created_at"], shown[-1]["id"]))
            if len(rows) > ACCOUNTS_PAGE
            else None,
        )

    def set_role(self, user: CurrentUser, target: UUID, role: str) -> Account:
        def work(conn: Connection[DictRow]) -> DictRow:
            repository.set_role(conn, target, role)
            row = repository.get_account(conn, target)
            assert row is not None
            return row

        return Account(**self._in_tx(user, work))

    def set_status(self, user: CurrentUser, target: UUID, status: str) -> Account:
        def work(conn: Connection[DictRow]) -> DictRow:
            repository.set_status(conn, target, status)
            row = repository.get_account(conn, target)
            assert row is not None
            return row

        return Account(**self._in_tx(user, work))

    def list_activity(self, user: CurrentUser, page: str | None) -> AccountActivityPage:
        if page is not None and _ACTIVITY_CURSOR.fullmatch(page) is None:
            raise errors.invalid_cursor()
        after = int(page) if page is not None else None
        rows = self._in_tx(user, lambda conn: repository.list_activity(conn, after=after, limit=ACTIVITY_PAGE + 1))
        shown = rows[:ACTIVITY_PAGE]
        return AccountActivityPage(
            items=[AccountActivityEntry(**row) for row in shown],
            next_cursor=str(shown[-1]["id"]) if len(rows) > ACTIVITY_PAGE else None,
        )

    # --- Base de conocimiento: lectura ----------------------------------------------------------------------------------------------

    def list_documents(self, user: CurrentUser, status: str | None) -> list[KbDocumentSummary]:
        rows = self._in_tx(user, lambda conn: repository.list_kb_documents(conn, status=status, limit=KB_LIST_MAX))
        return [KbDocumentSummary(**row) for row in rows]

    def get_document(self, user: CurrentUser, doc_id: UUID) -> KbDocument:
        return self._in_tx(user, lambda conn: self._document(conn, doc_id))

    def get_sync(self, user: CurrentUser) -> KbSync:
        return self._in_tx(user, self._sync_state)

    @staticmethod
    def _document(conn: Connection[DictRow], doc_id: UUID) -> KbDocument:
        row = repository.get_kb_document(conn, doc_id)
        if row is None:
            raise errors.kb_not_found()
        return KbDocument(**row)

    @staticmethod
    def _sync_state(conn: Connection[DictRow]) -> KbSync:
        row = repository.get_sync(conn)
        return KbSync(**row, status=sync_status(row["revision"], row["synced_revision"]))

    # --- Base de conocimiento: escritura --------------------------------------------------------------------------------------------

    def _valid(self, raw: KbDocumentInput) -> KbValues:
        """El documento validado por las reglas puras (todos los errores a la vez) y comprobado contra el contrato C4: lo que se guarda tiene que poder
        enviarse al agente, y una URL que el contrato no admite se rechaza aquí y no al publicar."""
        result = validate_kb_document(
            RawKbDocument(
                kind=raw.kind,
                title=raw.title,
                body=raw.body,
                publisher=raw.publisher,
                url=raw.url,
                valid_as_of=raw.valid_as_of,
            ),
            today_in_madrid(self.clock),
        )
        if result.values is None:
            raise errors.invalid_kb_document(result.errors)
        values = result.values
        try:
            KnowledgeDocument.model_validate(
                {
                    "id": uuid.uuid4(),
                    "version": 1,
                    "kind": values.kind,
                    "title": values.title,
                    "publisher": values.publisher,
                    "url": values.url,
                    "valid_as_of": values.valid_as_of,
                    "body": values.body,
                }
            )
        except ValidationError:
            raise errors.invalid_kb_document([FieldError("url", MESSAGES["url"])]) from None
        return values

    def create_document(self, user: CurrentUser, raw: KbDocumentInput) -> KbDocument:
        values = self._valid(raw)

        def work(conn: Connection[DictRow]) -> KbDocument:
            return self._document(conn, repository.save_draft(conn, None, values))

        return self._in_tx(user, work)

    def update_document(self, user: CurrentUser, doc_id: UUID, raw: KbDocumentInput) -> KbDocument:
        def work(conn: Connection[DictRow]) -> KbDocument:
            current = self._document(conn, doc_id)  # no existe: 404, antes de juzgar lo que llega
            if not can("save", current.status):
                raise errors.kb_wrong_state()
            repository.save_draft(conn, doc_id, self._valid(raw))
            return self._document(conn, doc_id)

        return self._in_tx(user, work)

    def create_version(self, user: CurrentUser, doc_id: UUID) -> KbDocument:
        def work(conn: Connection[DictRow]) -> KbDocument:
            current = self._document(conn, doc_id)
            if not can("new_version", current.status):
                raise errors.kb_wrong_state()
            return self._document(conn, repository.new_version(conn, current.document_key))

        return self._in_tx(user, work)

    def discard_document(self, user: CurrentUser, doc_id: UUID) -> None:
        def work(conn: Connection[DictRow]) -> None:
            if not can("discard", self._document(conn, doc_id).status):
                raise errors.kb_wrong_state()
            repository.discard_draft(conn, doc_id)

        self._in_tx(user, work)

    def publish_document(self, user: CurrentUser, doc_id: UUID, request_id: str) -> KbPublishResult:
        self._in_tx(
            user, lambda conn: repository.publish(conn, doc_id)
        )  # confirmada la publicación, se intenta sincronizar
        return KbPublishResult(document=self.get_document(user, doc_id), sync=self._synchronize(user, request_id))

    def retire_document(self, user: CurrentUser, doc_id: UUID, request_id: str) -> KbPublishResult:
        self._in_tx(user, lambda conn: repository.retire(conn, doc_id))
        return KbPublishResult(document=self.get_document(user, doc_id), sync=self._synchronize(user, request_id))

    def sync(self, user: CurrentUser, request_id: str) -> KbSync:
        """Reintenta la sincronización. Idempotente: sin nada pendiente no llama al agente."""
        return self._synchronize(user, request_id)

    # --- Sincronización con el agente (D-14) ----------------------------------------------------------------------------------------

    def _synchronize(self, user: CurrentUser, request_id: str) -> KbSync:
        for attempt in range(2):
            revision, snapshot = self._pending_snapshot(user)
            if snapshot is None:
                break
            outcome = self._send(snapshot, request_id)
            if outcome == "stale" and attempt == 0:
                # Otra sincronización más reciente ya está aplicada (contrato 1.2.0, D-11): no es un fallo. Se relee y, si aún queda algo pendiente,
                # se reenvía una sola vez con la instantánea nueva.
                continue
            if outcome != "stale":
                self._record(user, revision, None if outcome == "ok" else outcome)
            break
        return self.get_sync(user)

    def _record(self, user: CurrentUser, revision: int, error_code: SyncErrorCode | None) -> None:
        """Anota en otra transacción corta cómo acabó el envío de `revision`: la base solo marca esa revisión y ignora un resultado atrasado."""
        self._in_tx(user, lambda conn: repository.mark_synced(conn, revision, error_code))

    def _pending_snapshot(self, user: CurrentUser) -> tuple[int, KnowledgeSnapshot | None]:
        """La revisión vigente y la instantánea a enviar, o `None` si el agente ya la tiene. Transacción corta: la conexión se suelta antes de llamar."""

        def work(conn: Connection[DictRow]) -> tuple[int, list[DictRow] | None]:
            state = repository.get_sync(
                conn
            )  # la revisión primero, y después los documentos (ver `published_documents`)
            if sync_status(state["revision"], state["synced_revision"]) == "synced":
                return state["revision"], None
            return state["revision"], repository.published_documents(conn)

        revision, rows = self._in_tx(user, work)
        if rows is None:
            return revision, None
        return revision, KnowledgeSnapshot.model_validate(build_snapshot(revision, rows))

    def _send(self, snapshot: KnowledgeSnapshot, request_id: str) -> Outcome:
        """Una llamada al agente **sin conexión de base de datos**. Devuelve cómo acabó; nunca lanza `AgentsError`."""
        try:
            self.agents.sync_knowledge(snapshot, request_id=request_id)
        except AgentsError as error:
            if is_stale_revision(error):
                logger.info("kb_sync_stale", extra={"request_id": request_id, "revision": snapshot.revision})
                return "stale"
            code = sync_error_code(error)
            logger.warning(
                "kb_sync_failed",
                extra={
                    "request_id": request_id,
                    "revision": snapshot.revision,
                    "outcome": code,
                    "status": error.http_status,
                },
            )
            return code
        logger.info(
            "kb_sync",
            extra={
                "request_id": request_id,
                "revision": snapshot.revision,
                "documents": len(snapshot.documents),
                "outcome": "ok",
            },
        )
        return "ok"
