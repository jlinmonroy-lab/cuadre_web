"""SPEC-W-011 hito 2 · `app.log_agent_read`: la auditoría de las lecturas del agente (D-10, AC-18 y AC-20).

Se prueba como la ejecutaría la API (`user_transaction` con la identidad de cada persona del reparto) y se comprueba con privilegios de administrador
lo que queda en `activity_log`: la herramienta, parámetros de una lista cerrada, la conversación, la duración y el resultado. Nunca lo leído.
"""

import json
import uuid
from typing import Any

import pytest
from psycopg import Connection
from psycopg.rows import DictRow

from tests.support import Cast, Person, Pool, apply_scenario, attempt, call

TOOLS = ["buscar_facturas", "resumen_mes", "resumen_anio", "borrador_trimestre", "gastos_por_categoria"]


def log(pool: Pool, person: Person, tool: str, params: Any = None, conv: Any = None, ms: int = 12, ok: bool = True):
    return call(pool, person, "log_agent_read", tool, None if params is None else json.dumps(params), conv, ms, ok)


def rows_of(admin: Connection[DictRow], owner: Person) -> list[dict[str, Any]]:
    return admin.execute(
        "select category::text as category, action, actor_id, actor_role::text as actor_role, owner_id, entity_type, entity_id, metadata "
        "from public.activity_log where owner_id = %s and action = 'agent.tool_called' order by id",
        (owner.id,),
    ).fetchall()


def test_a_usuario_logs_a_read_with_only_the_closed_fields(
    app_pool: Pool, admin: Connection[DictRow], cast: Cast
) -> None:
    conv = uuid.uuid4()
    out = log(app_pool, cast.alicia, "resumen_mes", {"anio": 2026, "mes": 3}, str(conv), 87, True)
    assert not out.error, out.message
    (row,) = rows_of(admin, cast.alicia)
    assert (row["category"], row["actor_id"], row["actor_role"], row["owner_id"]) == (
        "data",
        cast.alicia.id,
        "usuario",
        cast.alicia.id,
    )
    assert (row["entity_type"], row["entity_id"]) == ("mcp_tool", "resumen_mes")
    assert row["metadata"] == {"params": {"anio": 2026, "mes": 3}, "conv": str(conv), "duration_ms": 87, "ok": True}


@pytest.mark.parametrize("tool", TOOLS)
def test_the_five_tools_are_accepted(app_pool: Pool, tool: str, cast: Cast) -> None:
    assert not log(app_pool, cast.alicia, tool).error


def test_the_params_may_be_omitted_the_conversation_may_be_absent_and_a_failed_read_is_logged(
    app_pool: Pool, admin: Connection[DictRow], cast: Cast
) -> None:
    assert not log(app_pool, cast.alicia, "buscar_facturas", None, None, 0, False).error
    (row,) = rows_of(admin, cast.alicia)
    assert row["metadata"] == {"params": {}, "conv": None, "duration_ms": 0, "ok": False}


def test_every_param_of_the_closed_list_is_accepted(app_pool: Pool, cast: Cast) -> None:
    params = {
        "tipo": "factura", "desde": "2026-01-01", "hasta": "2026-03-31", "tiene_cliente": True, "ambito": "nacional",
        "estado_cobro": "pendiente", "limite": 50, "anio": 2026, "mes": 3, "trimestre": 1, "modelo": "303",
    }  # fmt: skip
    assert not log(app_pool, cast.alicia, "buscar_facturas", params).error


def test_the_client_text_never_reaches_the_log(app_pool: Pool, admin: Connection[DictRow], cast: Cast) -> None:
    marker = "Cliente-Unico-7731"
    assert log(app_pool, cast.alicia, "buscar_facturas", {"cliente": marker}).sqlstate == "P0001"
    assert not log(app_pool, cast.alicia, "buscar_facturas", {"tiene_cliente": True}).error
    dump = json.dumps(rows_of(admin, cast.alicia), default=str)
    assert marker not in dump


@pytest.mark.parametrize("who", ["gina", "gus", "adan"])
def test_a_gestor_and_an_admin_cannot_log_an_agent_read(
    app_pool: Pool, admin: Connection[DictRow], cast: Cast, who: str
) -> None:
    apply_scenario(app_pool, cast, "active")
    assert log(app_pool, cast[who], "resumen_mes").sqlstate == "42501"
    assert rows_of(admin, cast[who]) == []


def test_a_suspended_account_cannot_log_an_agent_read(app_pool: Pool, admin: Connection[DictRow], cast: Cast) -> None:
    admin.execute("update public.profiles set status = 'suspended' where id = %s", (cast.alicia.id,))
    assert log(app_pool, cast.alicia, "resumen_mes").sqlstate == "42501"
    assert rows_of(admin, cast.alicia) == []


@pytest.mark.parametrize(
    ("tool", "params", "ms", "ok", "detail"),
    [
        ("desconocida", None, 1, True, "tool"),
        (None, None, 1, True, "tool"),
        ("resumen_mes", {"importe": 1}, 1, True, "params"),
        ("resumen_mes", {"cliente": "x"}, 1, True, "params"),
        ("resumen_mes", {"anio": {"a": 1}}, 1, True, "params"),
        ("resumen_mes", {"anio": [1]}, 1, True, "params"),
        ("resumen_mes", {"anio": None}, 1, True, "params"),
        ("resumen_mes", {"tipo": "x" * 33}, 1, True, "params"),
        ("resumen_mes", [1], 1, True, "params"),
        ("resumen_mes", None, -1, True, "duration"),
        ("resumen_mes", None, 600001, True, "duration"),
        ("resumen_mes", None, None, True, "duration"),
        ("resumen_mes", None, 1, None, "ok"),
    ],
)
def test_an_invalid_read_is_rejected_and_leaves_no_row(
    app_pool: Pool, admin: Connection[DictRow], cast: Cast, tool: Any, params: Any, ms: Any, ok: Any, detail: str
) -> None:
    out = log(app_pool, cast.alicia, tool, params, None, ms, ok)
    assert out.sqlstate == "P0001"
    assert "invalid_read" in (out.message or "")
    assert out.detail == detail
    assert rows_of(admin, cast.alicia) == []


def test_the_limits_of_the_duration_and_of_a_string_are_inclusive(app_pool: Pool, cast: Cast) -> None:
    assert not log(app_pool, cast.alicia, "resumen_mes", {"tipo": "x" * 32}, None, 600000).error


def test_the_agent_reads_are_not_visible_to_the_gestor_nor_to_the_admin_nor_to_another_usuario(
    app_pool: Pool, cast: Cast
) -> None:
    apply_scenario(app_pool, cast, "active")
    assert not log(app_pool, cast.alicia, "resumen_mes").error
    sql = "select category::text as category from public.activity_log where action = 'agent.tool_called'"
    assert [r["category"] for r in attempt(app_pool, cast.alicia, sql).rows] == ["data"]
    for who in ("gina", "beto", "adan"):
        assert attempt(app_pool, cast[who], sql).rows == [], who


def test_the_gestor_activity_category_does_not_include_the_agent_reads(
    app_pool: Pool, admin: Connection[DictRow], cast: Cast
) -> None:
    apply_scenario(app_pool, cast, "active")
    assert not log(app_pool, cast.alicia, "resumen_mes").error
    n = admin.execute(
        "select count(*) as n from public.activity_log where owner_id = %s and category = 'access' and action = 'agent.tool_called'",
        (cast.alicia.id,),
    ).fetchone()
    assert n is not None and n["n"] == 0


def test_the_function_is_not_executable_by_anon_nor_public(admin: Connection[DictRow]) -> None:
    row = admin.execute(
        "select has_function_privilege('anon', 'app.log_agent_read(text, jsonb, uuid, integer, boolean)', 'execute') as anon, "
        "has_function_privilege('authenticated', 'app.log_agent_read(text, jsonb, uuid, integer, boolean)', 'execute') as auth"
    ).fetchone()
    assert row is not None
    assert (row["anon"], row["auth"]) == (False, True)
