"""AC-11 · El administrador gestiona cuentas pero no ve ningún dato financiero (D3).

SPEC-W-015 AC-10 · Dos administradores no pueden degradarse a la vez (cerrojo asesor y segunda comprobación del rol).
"""

import threading
import time
import uuid
from typing import Any

import psycopg
import pytest
from psycopg import Connection
from psycopg.rows import DictRow

from cuadre.db import user_transaction
from tests.support import Cast, Outcome, Pool, apply_scenario, attempt, call


def count(pool: Pool, person, sql: str, params: tuple = ()) -> int:
    out = attempt(pool, person, sql, params)
    assert not out.error, out.message
    return out.rows[0]["n"]


def test_the_admin_sees_account_metadata_but_no_financial_rows(app_pool: Pool, cast: Cast) -> None:
    """AC-11 · «Ningún dato financiero» significa de otras cuentas: la ficha propia (vacía) la crea el trigger de alta para todos."""
    apply_scenario(app_pool, cast, "active")
    adan = cast.adan

    profiles = attempt(app_pool, adan, "select id, email, role, status, created_at from public.profiles")
    assert cast.ids() <= {r["id"] for r in profiles.rows}

    others = "select count(*) as n from public.business_profiles where owner_id <> %s"
    assert count(app_pool, adan, others, (adan.id,)) == 0
    assert count(app_pool, adan, "select count(*) as n from public.business_profiles") == 1, "solo la suya"
    assert count(app_pool, adan, "select count(*) as n from public.gestor_access") == 0
    assert count(app_pool, adan, "select count(*) as n from public.activity_log where category <> 'account'") == 0
    assert count(app_pool, adan, "select count(*) as n from public.activity_log where category = 'account'") >= 5


def test_the_admin_changes_roles_and_it_is_logged(app_pool: Pool, admin: Connection[DictRow], cast: Cast) -> None:
    assert not call(app_pool, cast.adan, "admin_set_role", cast.beto.id, "gestor").error
    role = admin.execute("select role from public.profiles where id = %s", (cast.beto.id,)).fetchone()
    assert role is not None and role["role"] == "gestor"

    log = admin.execute(
        "select actor_id, actor_role, category, metadata from public.activity_log "
        "where owner_id = %s and action = 'account.role_changed'",
        (cast.beto.id,),
    ).fetchone()
    assert log is not None
    assert (log["actor_id"], log["actor_role"], log["category"]) == (cast.adan.id, "admin", "account")
    assert log["metadata"] == {"from": "usuario", "to": "gestor"}

    # Y el cambio rige en la petición siguiente de Beto, sin renovar nada.
    assert attempt(app_pool, cast.beto, "select private.app_role()::text as r").rows[0]["r"] == "gestor"


def test_the_admin_suspends_and_reactivates(app_pool: Pool, cast: Cast) -> None:
    assert not call(app_pool, cast.adan, "admin_set_status", cast.beto.id, "suspended").error
    assert attempt(app_pool, cast.beto, "select private.app_role()::text as r").rows[0]["r"] is None
    assert not call(app_pool, cast.adan, "admin_set_status", cast.beto.id, "active").error
    assert attempt(app_pool, cast.beto, "select private.app_role()::text as r").rows[0]["r"] == "usuario"


def test_the_admin_cannot_modify_themselves(app_pool: Pool, admin: Connection[DictRow], cast: Cast) -> None:
    for function, argument in (("admin_set_role", "usuario"), ("admin_set_status", "suspended")):
        out = call(app_pool, cast.adan, function, cast.adan.id, argument)
        assert (out.sqlstate, out.message) == ("P0001", "cannot_modify_self")
    row = admin.execute("select role, status from public.profiles where id = %s", (cast.adan.id,)).fetchone()
    assert row == {"role": "admin", "status": "active"}


def test_the_admin_target_must_exist(app_pool: Pool, cast: Cast) -> None:
    out = call(app_pool, cast.adan, "admin_set_role", uuid.uuid4(), "gestor")
    assert (out.sqlstate, out.message) == ("P0001", "target_not_found")


def test_a_suspended_admin_has_no_powers(app_pool: Pool, admin: Connection[DictRow], cast: Cast) -> None:
    admin.execute("update public.profiles set status = 'suspended' where id = %s", (cast.adan.id,))
    assert call(app_pool, cast.adan, "admin_set_role", cast.beto.id, "gestor").sqlstate == "42501"


# --- SPEC-W-015 AC-10 · carrera entre administradores ---------------------------------------------------------------------------------------------


def _wait_until_blocked(admin: Connection[DictRow], function: str, timeout: float = 10.0) -> None:
    """Espera a que la llamada a `app.<function>` de otra conexión esté esperando un cerrojo asesor."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        row = admin.execute(
            "select count(*) as n from pg_stat_activity "
            "where wait_event_type = 'Lock' and wait_event = 'advisory' and query ilike %s",
            (f"%app.{function}%",),
        ).fetchone()
        if row is not None and row["n"] >= 1:
            return
        time.sleep(0.05)
    raise AssertionError(f"la llamada a app.{function} no llegó a esperar el cerrojo")


@pytest.mark.parametrize(("function", "argument"), [("admin_set_role", "usuario"), ("admin_set_status", "suspended")])
def test_two_admins_cannot_demote_each_other_at_once(
    app_pool: Pool, admin: Connection[DictRow], cast: Cast, function: str, argument: str
) -> None:
    """AC-10 · A degrada a B mientras B degrada a A: el primero que confirma gana y el otro, que ya no es administrador, recibe 42501.

    Sin el cerrojo, el segundo comprueba su rol ANTES de que el primero confirme y los dos terminan: quedarían las dos cuentas degradadas.
    """
    first, second = cast.adan, cast.beto
    admin.execute("update public.profiles set role = 'admin' where id = %s", (second.id,))

    result: dict[str, Outcome] = {}
    with user_transaction(app_pool, first.id) as conn:
        conn.execute(f"select app.{function}(%s, %s)", (second.id, argument))  # cerrojo tomado y SIN confirmar

        def other() -> None:
            result["out"] = call(app_pool, second, function, first.id, argument)

        thread = threading.Thread(target=other)
        thread.start()
        _wait_until_blocked(admin, function)
        assert thread.is_alive(), "la segunda llamada debería esperar al cerrojo"
    thread.join(timeout=10)
    assert not thread.is_alive()

    assert result["out"].sqlstate == "42501"
    row = admin.execute(
        "select id, role, status from public.profiles where id = any(%s)", ([first.id, second.id],)
    ).fetchall()
    by_id: dict[Any, dict[str, Any]] = {r["id"]: r for r in row}
    assert (by_id[first.id]["role"], by_id[first.id]["status"]) == ("admin", "active"), (
        "el ganador sigue siendo administrador activo"
    )
    degraded = (by_id[second.id]["role"], by_id[second.id]["status"])
    assert degraded in {("usuario", "active"), ("admin", "suspended")}


def test_a_second_admin_is_not_blocked_when_nobody_is_changing_accounts(
    app_pool: Pool, admin: Connection[DictRow], cast: Cast
) -> None:
    """El cerrojo solo serializa: dos cambios seguidos, sin solaparse, terminan los dos."""
    admin.execute("update public.profiles set role = 'admin' where id = %s", (cast.beto.id,))
    assert not call(app_pool, cast.adan, "admin_set_role", cast.gus.id, "gestor").error
    assert not call(app_pool, cast.beto, "admin_set_role", cast.gina.id, "usuario").error


def test_the_last_admin_guard_aborts_when_no_active_admin_is_left(admin: Connection[DictRow]) -> None:
    """AC-10 · `private.ensure_admin_remains` es la red de seguridad: con 0 administradores activos aborta con `last_admin`."""
    with pytest.raises(psycopg.errors.RaiseException) as caught, admin.transaction(force_rollback=True):
        admin.execute("update public.profiles set status = 'suspended' where role = 'admin'")
        admin.execute("select private.ensure_admin_remains()")
    assert "last_admin" in str(caught.value)
    assert caught.value.sqlstate == "P0001"


def test_the_last_admin_guard_passes_with_one_active_admin(admin: Connection[DictRow], cast: Cast) -> None:
    with admin.transaction(force_rollback=True):
        admin.execute(
            "update public.profiles set status = 'suspended' where role = 'admin' and id <> %s", (cast.adan.id,)
        )
        admin.execute("select private.ensure_admin_remains()")


def test_the_last_admin_guard_is_not_callable_by_the_application(app_pool: Pool, cast: Cast) -> None:
    for person in (cast.adan, cast.alicia, cast.gina):
        assert attempt(app_pool, person, "select private.ensure_admin_remains()").sqlstate == "42501"
