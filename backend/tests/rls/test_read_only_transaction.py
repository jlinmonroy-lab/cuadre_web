"""SPEC-W-011 hito 3 · `user_transaction(read_only=True)` (D-05, AC-06): la transacción del servidor MCP no puede escribir y solo lleva `sub` y `role`."""

import json

import psycopg.errors
import pytest
from psycopg import Connection
from psycopg.rows import DictRow

from cuadre.db import user_transaction
from tests.support import Cast, Pool, attempt


def failure(pool: Pool, cast: Cast, sql: str, params: tuple[object, ...] = ()) -> str | None:
    try:
        with user_transaction(pool, cast.alicia.id, read_only=True) as conn:
            conn.execute(sql, params)
    except Exception as error:  # noqa: BLE001 - se devuelve el SQLSTATE
        return getattr(error, "sqlstate", type(error).__name__)
    return None


def test_a_read_only_transaction_reads_what_the_person_owns(app_pool: Pool, cast: Cast) -> None:
    with user_transaction(app_pool, cast.alicia.id, read_only=True) as conn:
        rows = conn.execute("select id from public.profiles").fetchall()
        assert [r["id"] for r in rows] == [cast.alicia.id]


def test_it_is_read_only_and_runs_as_authenticated_with_only_sub_and_role(app_pool: Pool, cast: Cast) -> None:
    with user_transaction(app_pool, cast.alicia.id, read_only=True) as conn:
        row = conn.execute(
            "select current_setting('transaction_read_only') as ro, current_user::text as who, "
            "current_setting('request.jwt.claims') as claims"
        ).fetchone()
    assert row is not None
    assert (row["ro"], row["who"]) == ("on", "authenticated")
    claims = json.loads(row["claims"])
    assert claims["sub"] == str(cast.alicia.id) and claims["role"] == "authenticated"
    assert claims["aud"] == "authenticated"  # nunca la del token MCP (D-05)


@pytest.mark.parametrize(
    "sql",
    [
        "update public.profiles set display_name = 'x' where id = auth.uid()",
        "insert into public.activity_log (category, action) values ('data', 'forged')",
        "delete from public.profiles where id = auth.uid()",
        "select app.log_agent_read('resumen_mes', null, null, 1, true)",
    ],
)
def test_every_write_fails_with_25006(app_pool: Pool, cast: Cast, sql: str) -> None:
    assert failure(app_pool, cast, sql) == "25006"


def test_the_transaction_cannot_be_reopened_for_writing(app_pool: Pool, cast: Cast) -> None:
    assert failure(app_pool, cast, "set transaction read write") in {"25001", "25006"}
    assert failure(app_pool, cast, "set local transaction_read_only = off") == "25001"
    with (
        user_transaction(app_pool, cast.alicia.id, read_only=True) as conn,
        pytest.raises(psycopg.errors.ActiveSqlTransaction),  # la transacción ya empezó: no se puede volver a abrir
    ):
        conn.execute("set local transaction_read_only = off")


def test_without_read_only_the_transaction_still_writes(app_pool: Pool, admin: Connection[DictRow], cast: Cast) -> None:
    out = attempt(app_pool, cast.alicia, "select app.log_agent_read('resumen_mes', null, null, 1, true)")
    assert not out.error, out.message
    row = admin.execute(
        "select count(*) as n from public.activity_log where owner_id = %s and action = 'agent.tool_called'",
        (cast.alicia.id,),
    ).fetchone()
    assert row is not None and row["n"] == 1


def test_a_failed_write_leaves_nothing_behind(app_pool: Pool, admin: Connection[DictRow], cast: Cast) -> None:
    assert failure(app_pool, cast, "select app.log_agent_read('resumen_mes', null, null, 1, true)") == "25006"
    row = admin.execute(
        "select count(*) as n from public.activity_log where owner_id = %s and action = 'agent.tool_called'",
        (cast.alicia.id,),
    ).fetchone()
    assert row is not None and row["n"] == 0
