"""SPEC-W-015 · Base de conocimiento del chatbot en la base de datos (AC-03, AC-12 a AC-18, AC-22 y AC-23).

Las pruebas que escriben corren dentro de UNA transacción de la conexión de administrador que siempre se deshace: la base de pruebas no se limpia entre
tests, y los documentos publicados cuentan para el tope de 200, así que nada de lo que se publica aquí puede quedar confirmado.
Dentro de esa transacción se actúa como cada persona con `SET LOCAL ROLE` y las claims del JWT (lo mismo que hace `cuadre.db.user_transaction`).
"""

import json
import uuid
from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any

import psycopg
import pytest
from psycopg import Connection
from psycopg.rows import DictRow
from psycopg.types.json import Jsonb

from tests.support import Cast, Outcome, Person


def official(**over: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "kind": "official",
        "title": "Ley del IVA, artículo 20",
        "publisher": "BOE",
        "url": "https://www.boe.es/buscar/act.php?id=BOE-A-1992-28740",
        "valid_as_of": str(date.today() - timedelta(days=30)),
        "body": "Exenciones en operaciones interiores.",
    }
    return {**values, **over}


def app_help(**over: Any) -> dict[str, Any]:
    return {
        "kind": "app_help",
        "title": "Cómo emitir una factura",
        "body": "Entra en Facturas y pulsa Nueva factura.",
        **over,
    }


class Kb:
    """Una transacción única con rollback y la forma de actuar como cada persona dentro de ella."""

    def __init__(self, conn: Connection[DictRow], cast: Cast) -> None:
        self.conn = conn
        self.cast = cast

    def act(self, person: Person | None, sql: str, params: Any = None, *, role: str = "authenticated") -> Outcome:
        """Ejecuta como `person` (o como el dueño de la base si es None). Un error no aborta la transacción exterior (punto de guardado)."""
        try:
            with self.conn.transaction():
                if person is not None:
                    subject = str(person.id)
                    payload = {"aud": "authenticated", "role": "authenticated", "sub": subject}
                    self.conn.execute(f"SET LOCAL ROLE {role}")
                    self.conn.execute(
                        "SELECT set_config('request.jwt.claims', %s, true), set_config('request.jwt.claim.sub', %s, true)",
                        (json.dumps(payload), subject),
                    )
                cur = self.conn.execute(sql, params)
                rows = cur.fetchall() if cur.description else []
                outcome = Outcome(rows, cur.rowcount)
                # SET LOCAL sobrevive a RELEASE SAVEPOINT: sin esto el rol se filtraría a lo siguiente.
                self.conn.execute("RESET ROLE")
                return outcome
        except psycopg.Error as exc:
            return Outcome(
                [], 0, exc.sqlstate, str(exc).splitlines()[0], exc.diag.message_detail, exc.diag.constraint_name
            )

    def call(self, person: Person, function: str, *args: Any) -> Outcome:
        placeholders = ", ".join(["%s"] * len(args))
        return self.act(person, f"select app.{function}({placeholders}) as r", args)

    def ok(self, person: Person, function: str, *args: Any) -> Any:
        out = self.call(person, function, *args)
        assert not out.error, f"{function}: {out.message} ({out.detail})"
        return out.rows[0]["r"]

    def save(self, values: dict[str, Any], doc_id: uuid.UUID | None = None, person: Person | None = None) -> uuid.UUID:
        return self.ok(person or self.cast.adan, "kb_save_draft", doc_id, Jsonb(values))

    def doc(self, doc_id: uuid.UUID) -> dict[str, Any]:
        row = self.conn.execute("select * from public.kb_documents where id = %s", (doc_id,)).fetchone()
        assert row is not None
        return row

    def sync(self) -> dict[str, Any]:
        row = self.conn.execute("select * from public.kb_sync").fetchone()
        assert row is not None
        return row

    def owner(self, sql: str, params: Any = None) -> Outcome:
        return self.act(None, sql, params)

    def insert(self, **over: Any) -> uuid.UUID:
        """Inserta directamente (como dueño de la base, saltando las funciones) un documento mínimo."""
        values: dict[str, Any] = {
            "document_key": uuid.uuid4(),
            "version": 1,
            "kind": "app_help",
            "title": "Directo",
            "body": "Texto",
            **over,
        }
        columns = ", ".join(values)
        out = self.owner(
            f"insert into public.kb_documents ({columns}) values ({', '.join(['%s'] * len(values))}) returning id",
            list(values.values()),
        )
        assert not out.error, f"{out.message} ({out.constraint})"
        return out.rows[0]["id"]


@pytest.fixture
def kb(admin: Connection[DictRow], cast: Cast) -> Iterator[Kb]:
    with admin.transaction(force_rollback=True):
        yield Kb(admin, cast)


# --- AC-03 y AC-23 · quién lee y quién escribe ---------------------------------------------------------------------------------------------------


def test_only_the_admin_reads_the_knowledge_base(kb: Kb) -> None:
    kb.insert(title="Visible solo para el administrador")
    for person in (kb.cast.alicia, kb.cast.beto, kb.cast.gina, kb.cast.gus):
        for table in ("kb_documents", "kb_sync"):
            out = kb.act(person, f"select count(*) as n from public.{table}")
            assert out.rows[0]["n"] == 0, f"{person.key} lee {table}"
    assert kb.act(kb.cast.adan, "select count(*) as n from public.kb_documents").rows[0]["n"] >= 1
    assert kb.act(kb.cast.adan, "select count(*) as n from public.kb_sync").rows[0]["n"] == 1


def test_an_active_gestor_link_does_not_open_the_knowledge_base(kb: Kb) -> None:
    kb.insert()
    invite = kb.act(
        kb.cast.alicia,
        "insert into public.gestor_access (owner_id, gestor_email) values (%s, %s) returning id",
        (kb.cast.alicia.id, kb.cast.gina.email),
    )
    assert not invite.error
    assert not kb.call(kb.cast.gina, "accept_gestor_access", invite.rows[0]["id"]).error
    assert kb.act(kb.cast.gina, "select count(*) as n from public.kb_documents").rows[0]["n"] == 0


def test_a_suspended_admin_reads_nothing(kb: Kb) -> None:
    kb.insert()
    kb.owner("update public.profiles set status = 'suspended' where id = %s", (kb.cast.adan.id,))
    assert kb.act(kb.cast.adan, "select count(*) as n from public.kb_documents").rows[0]["n"] == 0


@pytest.mark.parametrize("who", ["adan", "alicia", "gina"])
def test_nobody_writes_the_tables_directly(kb: Kb, who: str) -> None:
    person = getattr(kb.cast, who)
    doc = kb.insert()
    statements = [
        "insert into public.kb_documents (document_key, version, kind, title, body) values (gen_random_uuid(), 1, 'app_help', 'x', 'y')",
        f"update public.kb_documents set title = 'hacked' where id = '{doc}'",
        f"delete from public.kb_documents where id = '{doc}'",
        "update public.kb_sync set revision = revision + 1",
        "insert into public.kb_sync (id) values (true)",
        "delete from public.kb_sync",
        "truncate public.kb_documents",
    ]
    for sql in statements:
        out = kb.act(person, sql)
        assert out.sqlstate == "42501", f"{who} ejecutó: {sql} ({out.sqlstate})"


def test_service_role_cannot_write_the_tables_either(kb: Kb) -> None:
    doc = kb.insert()
    for sql in (
        "insert into public.kb_documents (document_key, version, kind, title, body) values (gen_random_uuid(), 1, 'app_help', 'x', 'y')",
        f"update public.kb_documents set title = 'hacked' where id = '{doc}'",
        f"delete from public.kb_documents where id = '{doc}'",
        "update public.kb_sync set revision = revision + 1",
    ):
        out = kb.act(kb.cast.adan, sql, role="service_role")
        assert out.sqlstate == "42501", sql


# --- Las funciones piden un administrador activo --------------------------------------------------------------------------------------------------

FUNCTIONS = [
    ("kb_save_draft", lambda: (None, Jsonb(app_help()))),
    ("kb_new_version", lambda: (uuid.uuid4(),)),
    ("kb_discard_draft", lambda: (uuid.uuid4(),)),
    ("kb_publish", lambda: (uuid.uuid4(),)),
    ("kb_retire", lambda: (uuid.uuid4(),)),
    ("kb_mark_synced", lambda: (0, None)),
]


@pytest.mark.parametrize(("function", "args"), FUNCTIONS, ids=[f for f, _ in FUNCTIONS])
@pytest.mark.parametrize("who", ["alicia", "gina", "suspended_admin"])
def test_the_functions_require_an_active_admin(kb: Kb, function: str, args: Any, who: str) -> None:
    if who == "suspended_admin":
        kb.owner("update public.profiles set status = 'suspended' where id = %s", (kb.cast.adan.id,))
        person = kb.cast.adan
    else:
        person = getattr(kb.cast, who)
    out = kb.call(person, function, *args())
    assert out.sqlstate == "42501"
    assert (
        kb.conn.execute("select count(*) as n from public.kb_documents where created_by = %s", (person.id,)).fetchone()[
            "n"
        ]
        == 0
    )


# --- AC-12 y AC-13 · guardar un borrador ----------------------------------------------------------------------------------------------------------


def test_save_creates_version_one_of_a_new_document(kb: Kb) -> None:
    official_id = kb.save(official(title="  Ley del IVA  "))
    row = kb.doc(official_id)
    assert (row["version"], row["status"], row["kind"], row["created_by"]) == (1, "draft", "official", kb.cast.adan.id)
    assert row["title"] == "Ley del IVA", "el título se guarda recortado"
    assert row["published_at"] is None and row["retired_at"] is None

    help_row = kb.doc(kb.save(app_help()))
    assert (help_row["kind"], help_row["publisher"], help_row["url"], help_row["valid_as_of"]) == (
        "app_help",
        None,
        None,
        None,
    )
    assert help_row["document_key"] != row["document_key"]


def test_empty_optional_texts_count_as_absent(kb: Kb) -> None:
    row = kb.doc(kb.save(app_help(publisher="   ", url="", valid_as_of="")))
    assert (row["publisher"], row["url"], row["valid_as_of"]) == (None, None, None)


def test_save_updates_only_a_draft(kb: Kb) -> None:
    doc_id = kb.save(app_help())
    assert kb.save(app_help(title="Otro título"), doc_id) == doc_id
    assert kb.doc(doc_id)["title"] == "Otro título"

    assert kb.call(kb.cast.adan, "kb_save_draft", uuid.uuid4(), Jsonb(app_help())).message == "kb_not_found"
    kb.ok(kb.cast.adan, "kb_publish", doc_id)
    out = kb.call(kb.cast.adan, "kb_save_draft", doc_id, Jsonb(app_help(title="Tarde")))
    assert (out.sqlstate, out.message) == ("P0001", "kb_wrong_state")
    assert kb.doc(doc_id)["title"] == "Otro título"


INVALID = [
    ("title", app_help(title="   ")),
    ("title", app_help(title="x" * 201)),
    ("title", app_help(title="dos\nlíneas")),
    ("kind", app_help(kind="otra")),
    ("kind", app_help(kind=None)),
    ("body", app_help(body="   ")),
    ("body", app_help(body="x" * 50001)),
    ("body", app_help(body="control\x07")),
    ("publisher", official(publisher=None)),
    ("publisher", official(publisher="x" * 121)),
    ("publisher", app_help(publisher="BOE")),
    ("url", official(url=None)),
    ("url", official(url="http://www.boe.es/ley")),
    ("url", official(url="https://usuario@www.boe.es/ley")),
    ("url", official(url="https://www.boe.es/con espacio")),
    ("url", official(url="https://" + "a" * 500 + ".es")),
    ("url", app_help(url="https://www.boe.es")),
    ("valid_as_of", official(valid_as_of=None)),
    ("valid_as_of", official(valid_as_of=str(date.today() + timedelta(days=2)))),
    ("valid_as_of", official(valid_as_of="2026-13-40")),
    ("valid_as_of", official(valid_as_of="hoy")),
    ("valid_as_of", app_help(valid_as_of="01/02/2026")),
]


@pytest.mark.parametrize("field", sorted({f for f, _ in INVALID}))
def test_an_invalid_document_names_the_failing_field(kb: Kb, field: str) -> None:
    cases = [values for f, values in INVALID if f == field]
    assert cases
    for values in cases:
        out = kb.call(kb.cast.adan, "kb_save_draft", None, Jsonb(values))
        assert (out.sqlstate, out.message, out.detail) == ("P0001", "invalid_kb_document", field), values
    assert (
        kb.conn.execute(
            "select count(*) as n from public.kb_documents where created_by = %s", (kb.cast.adan.id,)
        ).fetchone()["n"]
        == 0
    )


def test_values_must_be_a_json_object(kb: Kb) -> None:
    for bad in (Jsonb([1, 2]), Jsonb("texto"), None):
        out = kb.call(kb.cast.adan, "kb_save_draft", None, bad)
        assert (out.message, out.detail) == ("invalid_kb_document", "values")


def test_the_table_checks_are_the_safety_net_behind_the_function(kb: Kb) -> None:
    """Quien se salte las funciones (dueño de la base) tampoco puede guardar un documento mal formado."""
    # Postgres informa de la primera restricción que salta (por orden alfabético): `kind` y `status` fuera de lista las frena la que fija cada rama.
    cases = {
        "kb_documents_kind_rules": {"kind": "otra"},
        "kb_documents_status_dates": {"status": "archived"},
        "kb_documents_version_positive": {"version": 0},
        "kb_documents_title_shape": {"title": " con espacios "},
        "kb_documents_body_shape": {"body": ""},
    }
    extra_cases = [
        ("kb_documents_kind_rules", {"kind": "official"}),
        ("kb_documents_status_dates", {"status": "published"}),
        ("kb_documents_status_dates", {"status": "retired", "published_at": "2026-01-01"}),
    ]
    for constraint, over in [*cases.items(), *extra_cases]:
        out = kb.owner(
            "insert into public.kb_documents (document_key, version, kind, title, body, status, published_at, retired_at) "
            "values (gen_random_uuid(), %(version)s, %(kind)s, %(title)s, %(body)s, %(status)s, %(published_at)s, %(retired_at)s)",
            {
                "version": 1,
                "kind": "app_help",
                "title": "ok",
                "body": "ok",
                "status": "draft",
                "published_at": None,
                "retired_at": None,
                **over,
            },
        )
        assert (out.sqlstate, out.constraint) == ("23514", constraint), over
    out = kb.owner("insert into public.kb_sync (id) values (false)")
    assert (out.sqlstate, out.constraint) == ("23514", "kb_sync_single_row")
    out = kb.owner("update public.kb_sync set synced_revision = revision + 1")
    assert out.constraint == "kb_sync_revision_values"
    out = kb.owner("update public.kb_sync set last_error_code = 'otro'")
    assert out.constraint == "kb_sync_last_error_code"


# --- AC-14 a AC-17 · publicar, versionar, retirar y descartar -------------------------------------------------------------------------------------


def test_the_whole_life_of_a_document(kb: Kb) -> None:
    adan = kb.cast.adan
    first = kb.save(official())
    revision = kb.sync()["revision"]

    assert kb.ok(adan, "kb_publish", first) == revision + 1
    published = kb.doc(first)
    assert (published["status"], published["version"]) == ("published", 1)
    assert published["published_at"] is not None and published["retired_at"] is None
    assert kb.sync()["revision"] == revision + 1
    assert kb.sync()["updated_by"] == adan.id

    second = kb.ok(adan, "kb_new_version", published["document_key"])
    copy = kb.doc(second)
    assert (copy["status"], copy["version"], copy["document_key"]) == ("draft", 2, published["document_key"])
    assert {k: copy[k] for k in ("kind", "title", "publisher", "url", "valid_as_of", "body")} == {
        k: published[k] for k in ("kind", "title", "publisher", "url", "valid_as_of", "body")
    }
    out = kb.call(adan, "kb_new_version", published["document_key"])
    assert (out.sqlstate, out.message) == ("P0001", "kb_wrong_state"), "con un borrador abierto no hay otra versión"

    kb.save(official(body="Texto revisado."), second)
    assert kb.ok(adan, "kb_publish", second) == revision + 2
    old, new = kb.doc(first), kb.doc(second)
    assert (old["status"], new["status"]) == ("retired", "published")
    assert old["retired_at"] == new["published_at"], "se retira y se publica en el mismo instante"
    published_for_key = kb.conn.execute(
        "select count(*) as n from public.kb_documents where document_key = %s and status = 'published'",
        (new["document_key"],),
    ).fetchone()
    assert published_for_key is not None and published_for_key["n"] == 1

    assert kb.ok(adan, "kb_retire", second) == revision + 3
    assert kb.doc(second)["status"] == "retired"
    out = kb.call(adan, "kb_retire", second)
    assert out.message == "kb_wrong_state"

    third = kb.ok(adan, "kb_new_version", new["document_key"])
    assert kb.doc(third)["version"] == 3, "una nueva versión también sale de un retirado"
    assert kb.call(adan, "kb_discard_draft", third).error is False
    assert kb.conn.execute("select count(*) as n from public.kb_documents where id = %s", (third,)).fetchone()["n"] == 0
    assert kb.sync()["revision"] == revision + 3, "descartar no cambia la revisión"


def test_wrong_state_and_missing_documents(kb: Kb) -> None:
    adan = kb.cast.adan
    draft = kb.save(app_help())
    assert kb.call(adan, "kb_retire", draft).message == "kb_wrong_state"
    kb.ok(adan, "kb_publish", draft)
    assert kb.call(adan, "kb_publish", draft).message == "kb_wrong_state"
    assert kb.call(adan, "kb_discard_draft", draft).message == "kb_wrong_state"
    for function in ("kb_publish", "kb_retire", "kb_discard_draft", "kb_new_version"):
        assert kb.call(adan, function, uuid.uuid4()).message == "kb_not_found"


def test_the_database_allows_one_published_and_one_draft_per_document(kb: Kb) -> None:
    key = uuid.uuid4()
    kb.insert(document_key=key, version=1, status="published", published_at="2026-01-01")
    out = kb.owner(
        "insert into public.kb_documents (document_key, version, kind, title, body, status, published_at) "
        "values (%s, 2, 'app_help', 'x', 'y', 'published', now())",
        (key,),
    )
    assert (out.sqlstate, out.constraint) == ("23505", "kb_one_published_per_key")
    kb.insert(document_key=key, version=3)
    out = kb.owner(
        "insert into public.kb_documents (document_key, version, kind, title, body) values (%s, 4, 'app_help', 'x', 'y')",
        (key,),
    )
    assert (out.sqlstate, out.constraint) == ("23505", "kb_one_draft_per_key")


# --- AC-18 · tope de 200 publicados ---------------------------------------------------------------------------------------------------------------


def test_the_limit_is_200_published_documents(kb: Kb) -> None:
    adan = kb.cast.adan
    already = kb.conn.execute("select count(*) as n from public.kb_documents where status = 'published'").fetchone()[
        "n"
    ]
    assert already <= 198, "la base de pruebas tiene demasiados publicados confirmados"
    kb.owner(
        "insert into public.kb_documents (document_key, version, kind, title, body, status, published_at) "
        "select gen_random_uuid(), 1, 'app_help', 'Relleno ' || g, 'Texto', 'published', now() from generate_series(1, %s) g",
        (199 - already,),
    )
    last, extra = kb.save(app_help(title="El 200")), kb.save(app_help(title="El 201"))
    kb.ok(adan, "kb_publish", last)  # el 200.º cabe
    revision = kb.sync()["revision"]
    out = kb.call(adan, "kb_publish", extra)
    assert (out.sqlstate, out.message) == ("P0001", "kb_limit_reached")
    assert kb.doc(extra)["status"] == "draft" and kb.sync()["revision"] == revision

    # Con 200 publicados, una versión nueva de uno de ellos sustituye a la anterior y no suma.
    key = kb.doc(last)["document_key"]
    again = kb.ok(adan, "kb_new_version", key)
    assert kb.ok(adan, "kb_publish", again) == revision + 1
    count = kb.conn.execute("select count(*) as n from public.kb_documents where status = 'published'").fetchone()
    assert count is not None and count["n"] == 200


# --- AC-15 · lo publicado no se toca, venga de donde venga ----------------------------------------------------------------------------------------


def test_a_published_document_cannot_be_changed_even_by_the_database_owner(kb: Kb) -> None:
    doc = kb.insert(status="published", published_at="2026-01-01")
    for sql in (
        f"update public.kb_documents set body = 'otro texto' where id = '{doc}'",
        f"update public.kb_documents set title = 'otro' where id = '{doc}'",
        f"update public.kb_documents set status = 'draft', published_at = null where id = '{doc}'",
        f"update public.kb_documents set status = 'retired' where id = '{doc}'",  # sin retired_at: lo frena el CHECK
        # Retirar y, de paso, cambiar el texto: solo lo frena el trigger.
        f"update public.kb_documents set status = 'retired', retired_at = now(), body = 'cambiado al retirar' where id = '{doc}'",
        f"update public.kb_documents set status = 'retired', retired_at = now(), title = 'cambiado al retirar' where id = '{doc}'",
        f"update public.kb_documents set version = 9 where id = '{doc}'",
        f"update public.kb_documents set created_by = '{kb.cast.beto.id}' where id = '{doc}'",
        f"delete from public.kb_documents where id = '{doc}'",
        "truncate public.kb_documents",
    ):
        out = kb.owner(sql)
        assert out.error, f"se permitió: {sql}"
    assert kb.doc(doc)["title"] == "Directo"


def test_a_retired_document_is_frozen_and_a_draft_cannot_jump_to_retired(kb: Kb) -> None:
    retired = kb.insert(status="retired", published_at="2026-01-01", retired_at="2026-02-01")
    assert (
        kb.owner(f"update public.kb_documents set body = 'x' where id = '{retired}'").message == "kb_document_immutable"
    )
    assert kb.owner(f"delete from public.kb_documents where id = '{retired}'").message == "kb_document_immutable"
    draft = kb.insert()
    out = kb.owner(
        f"update public.kb_documents set status = 'retired', published_at = now(), retired_at = now() where id = '{draft}'"
    )
    assert out.message == "kb_document_immutable"
    assert not kb.owner(f"update public.kb_documents set body = 'cambia' where id = '{draft}'").error


def test_deleting_the_admin_account_keeps_the_documents(kb: Kb) -> None:
    """`created_by` pasa a NULL por la acción de la clave ajena y el trigger lo deja pasar aunque el documento esté publicado."""
    doc = kb.insert(status="published", published_at="2026-01-01", created_by=kb.cast.adan.id)
    out = kb.owner("delete from public.profiles where id = %s", (kb.cast.adan.id,))
    assert not out.error, out.message
    row = kb.doc(doc)
    assert (row["status"], row["created_by"]) == ("published", None)


def test_the_single_sync_row_cannot_be_deleted(kb: Kb) -> None:
    assert kb.owner("delete from public.kb_sync").message == "kb_document_immutable"
    assert kb.owner("truncate public.kb_sync").message == "kb_document_immutable"


# --- AC-22 · auditoría sin contenido --------------------------------------------------------------------------------------------------------------


def test_the_audit_log_records_every_action_without_content(kb: Kb) -> None:
    adan = kb.cast.adan
    secret = official(
        title="Título reservado xyz",
        publisher="Organismo reservado xyz",
        url="https://reservado.example/xyz",
        body="Cuerpo reservado xyz",
    )
    doc = kb.save(secret)
    kb.ok(adan, "kb_publish", doc)
    new = kb.ok(adan, "kb_new_version", kb.doc(doc)["document_key"])
    kb.ok(adan, "kb_discard_draft", new)
    kb.ok(adan, "kb_retire", doc)
    revision = kb.sync()["revision"]
    kb.ok(adan, "kb_mark_synced", revision, None)
    kb.ok(adan, "kb_mark_synced", revision, "agents_unavailable")

    rows = kb.conn.execute(
        "select action, category, actor_id, actor_role, owner_id, entity_type, metadata::text as metadata "
        "from public.activity_log where action like 'kb.%%' and actor_id = %s order by id",
        (adan.id,),
    ).fetchall()
    assert [r["action"] for r in rows] == [
        "kb.document_saved",
        "kb.document_published",
        "kb.document_saved",
        "kb.document_discarded",
        "kb.document_retired",
        "kb.synced",
        "kb.synced",
    ]
    for row in rows:
        assert (row["category"], row["actor_role"], row["owner_id"]) == ("account", "admin", None)
        assert "xyz" not in row["metadata"] and "reservado" not in row["metadata"].lower()
    document_rows = [r for r in rows if r["entity_type"] == "kb_document"]
    for row in document_rows:
        assert set(json.loads(row["metadata"])) == {"document_key", "version", "kind"}
    assert set(json.loads(rows[-1]["metadata"])) == {"revision", "ok", "error_code"}

    assert kb.act(adan, "select count(*) as n from public.activity_log where action like 'kb.%%'").rows[0]["n"] >= len(
        rows
    )
    for person in (kb.cast.alicia, kb.cast.gina):
        assert (
            kb.act(person, "select count(*) as n from public.activity_log where action like 'kb.%%'").rows[0]["n"] == 0
        )


# --- Sincronización con el agente -----------------------------------------------------------------------------------------------------------------


def test_mark_synced_follows_the_revision(kb: Kb) -> None:
    adan = kb.cast.adan
    start = kb.sync()
    doc = kb.save(app_help())
    r1 = kb.ok(adan, "kb_publish", kb.save(app_help(title="Uno")))
    r2 = kb.ok(adan, "kb_publish", doc)
    assert (r1, r2) == (start["revision"] + 1, start["revision"] + 2)

    kb.ok(adan, "kb_mark_synced", r2, "agents_unavailable")
    row = kb.sync()
    assert (row["last_error_code"], row["synced_revision"]) == ("agents_unavailable", start["synced_revision"])

    kb.ok(
        adan, "kb_mark_synced", r1, None
    )  # llega tarde un éxito de la revisión anterior: avanza, pero no borra el error
    row = kb.sync()
    assert (row["synced_revision"], row["last_error_code"]) == (r1, "agents_unavailable")

    kb.ok(adan, "kb_mark_synced", r2, None)
    row = kb.sync()
    assert (row["synced_revision"], row["last_error_code"], row["revision"]) == (r2, None, r2)
    assert row["synced_at"] is not None and row["updated_by"] == adan.id

    kb.ok(adan, "kb_mark_synced", r1, "agents_rejected")  # un fallo atrasado no pisa lo ya sincronizado
    row = kb.sync()
    assert (row["synced_revision"], row["last_error_code"]) == (r2, None)

    kb.ok(adan, "kb_mark_synced", r1, None)  # un éxito atrasado no hace retroceder la revisión sincronizada
    assert kb.sync()["synced_revision"] == r2


def test_mark_synced_rejects_what_does_not_exist(kb: Kb) -> None:
    adan = kb.cast.adan
    current = kb.sync()["revision"]
    for revision in (current + 1, -1, None):
        assert kb.call(adan, "kb_mark_synced", revision, None).message == "invalid_sync_revision"
    assert kb.call(adan, "kb_mark_synced", current, "otro_codigo").message == "invalid_sync_error"
    for code in ("agents_unavailable", "agents_rejected", "agents_invalid_response"):
        assert not kb.call(adan, "kb_mark_synced", current, code).error
