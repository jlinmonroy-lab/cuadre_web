"""SPEC-W-011 hito 4 · La auditoría de las lecturas del agente y los errores de herramienta (D-10, D-15, AC-17, AC-18, AC-19 y AC-20).

Las lecturas reales de las herramientas llegan en los hitos 5 y 6: aquí el circuito se prueba con handlers de prueba que devuelven los ejemplos del contrato.
"""

import json
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from psycopg import Connection
from psycopg.rows import DictRow

from cuadre.mcp import repository
from cuadre.mcp.errors import ToolFailure
from cuadre_contracts.mcp_tools import BuscarFacturasOutput
from tests.mcp.conftest import McpApi, example_output, valid_summary
from tests.support import Cast, Person, Pool, apply_scenario

Audit = Callable[[Person], list[dict[str, Any]]]
MARK = "Cliente-Unico-7731"


def result_of(response: Any) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()["result"]
    return result


def test_a_successful_call_returns_the_output_and_is_audited_with_only_the_closed_fields(
    mcp: McpApi, audit: Audit
) -> None:
    mcp.serve({"resumen_anio": valid_summary})
    conversation = uuid.uuid4()
    token = mcp.token(mcp.cast.alicia, conversation=conversation)
    result = result_of(mcp.call("resumen_anio", {"anio": 2026}, token))
    assert result["isError"] is False
    assert result["structuredContent"] == example_output("resumen_anio")
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    (row,) = audit(mcp.cast.alicia)
    assert (row["category"], row["actor_id"], row["actor_role"], row["owner_id"]) == (
        "data",
        mcp.cast.alicia.id,
        "usuario",
        mcp.cast.alicia.id,
    )
    assert (row["entity_type"], row["entity_id"]) == ("mcp_tool", "resumen_anio")
    meta = row["metadata"]
    assert meta["params"] == {"anio": 2026} and meta["conv"] == str(conversation) and meta["ok"] is True
    assert isinstance(meta["duration_ms"], int) and 0 <= meta["duration_ms"] < 600000
    assert set(meta) == {"params", "conv", "duration_ms", "ok"}


def test_neither_the_returned_data_nor_the_client_text_is_ever_stored(
    mcp: McpApi, audit: Audit, admin: Connection[DictRow]
) -> None:
    output = example_output("buscar_facturas")
    output["items"][0]["contraparte"] = MARK  # el dato leído lleva la marca: tampoco debe quedar en la auditoría
    mcp.serve({"buscar_facturas": lambda conn, params: BuscarFacturasOutput.model_validate(output)})
    result = result_of(
        mcp.call("buscar_facturas", {"cliente": MARK, "tipo": "emitida", "limite": 5}, mcp.token(mcp.cast.alicia))
    )
    assert MARK in json.dumps(result)  # sí se devuelve a quien lo pidió
    (row,) = audit(mcp.cast.alicia)
    assert row["metadata"]["params"] == {"tipo": "emitida", "limite": 5, "tiene_cliente": True}
    stored = admin.execute("select * from public.activity_log where owner_id = %s", (mcp.cast.alicia.id,)).fetchall()
    assert MARK not in json.dumps(stored, default=str)
    assert str(example_output("buscar_facturas")["totales_emitidas"]["total_cents"]) not in json.dumps(row["metadata"])


@pytest.mark.parametrize(
    ("arguments", "field"),
    [({"anio": 1900}, "anio"), ({"anio": "dos mil"}, "anio"), ({}, "anio"), ({"anio": 2026.5}, "anio")],
)
def test_invalid_arguments_are_a_tool_error_the_model_can_fix_and_are_audited_as_failed(
    mcp: McpApi, audit: Audit, arguments: dict[str, Any], field: str
) -> None:
    mcp.serve({"resumen_anio": valid_summary})
    result = result_of(mcp.call("resumen_anio", arguments, mcp.token(mcp.cast.alicia)))
    assert result["isError"] is True
    assert result["structuredContent"]["code"] == "invalid_params"
    message = result["structuredContent"]["message"]
    assert field in message and "dos mil" not in message and "1900" not in message and "2026.5" not in message
    (row,) = audit(mcp.cast.alicia)
    assert row["metadata"]["ok"] is False


def test_missing_arguments_default_to_an_empty_object(mcp: McpApi) -> None:
    mcp.serve({"resumen_anio": valid_summary})
    response = mcp.rpc("tools/call", {"name": "resumen_anio"}, mcp.token(mcp.cast.alicia))
    assert result_of(response)["structuredContent"]["code"] == "invalid_params"


def test_unknown_arguments_are_ignored_as_the_contract_says(mcp: McpApi) -> None:
    mcp.serve({"resumen_anio": valid_summary})
    result = result_of(mcp.call("resumen_anio", {"anio": 2026, "extra": "x"}, mcp.token(mcp.cast.alicia)))
    assert result["isError"] is False


def test_a_tool_failure_is_returned_as_the_contract_tool_error(mcp: McpApi, audit: Audit) -> None:
    def empty(conn: Connection[DictRow], params: Any) -> Any:
        raise ToolFailure("no_data", "No hay documentos en ese periodo.")

    mcp.serve({"resumen_anio": empty})
    result = result_of(mcp.call("resumen_anio", {"anio": 2026}, mcp.token(mcp.cast.alicia)))
    assert result["isError"] is True
    assert result["structuredContent"] == {"code": "no_data", "message": "No hay documentos en ese periodo."}
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    assert audit(mcp.cast.alicia)[0]["metadata"]["ok"] is False


def test_an_unexpected_failure_is_internal_without_trace_or_detail_and_never_a_500(
    mcp: McpApi, audit: Audit, caplog: pytest.LogCaptureFixture
) -> None:
    def boom(conn: Connection[DictRow], params: Any) -> Any:
        raise RuntimeError("detalle-interno C:\\ruta\\secreta password=hunter2")

    mcp.serve({"resumen_anio": boom})
    response = mcp.call("resumen_anio", {"anio": 2026}, mcp.token(mcp.cast.alicia))
    result = result_of(response)
    assert result["structuredContent"]["code"] == "internal" and result["isError"] is True
    for leaked in ("detalle-interno", "ruta", "hunter2", "Traceback", "RuntimeError"):
        assert leaked not in response.text
    assert "hunter2" not in caplog.text
    assert audit(mcp.cast.alicia)[0]["metadata"]["ok"] is False


@pytest.mark.parametrize("bad", [{"anio": 2026}, {}, None, "texto"])
def test_an_output_that_does_not_validate_is_internal_and_not_delivered(mcp: McpApi, bad: Any) -> None:
    mcp.serve({"resumen_anio": lambda conn, params: bad})
    response = mcp.call("resumen_anio", {"anio": 2026}, mcp.token(mcp.cast.alicia))
    result = result_of(response)
    assert result["structuredContent"]["code"] == "internal" and "2026" not in result["structuredContent"]["message"]


def test_a_tool_without_a_registered_read_answers_internal_and_not_available(mcp: McpApi, audit: Audit) -> None:
    mcp.serve({})  # el registro de lecturas vacío: ninguna herramienta tiene lectura
    result = result_of(mcp.call("gastos_por_categoria", {"anio": 2026}, mcp.token(mcp.cast.alicia)))
    assert result["isError"] is True and result["structuredContent"]["code"] == "internal"
    assert "no está disponible" in result["structuredContent"]["message"]
    assert audit(mcp.cast.alicia)[0]["metadata"]["ok"] is False


def test_the_audit_fails_closed_no_data_and_no_half_written_row(
    mcp: McpApi, audit: Audit, monkeypatch: pytest.MonkeyPatch
) -> None:
    mcp.serve({"resumen_anio": valid_summary})

    def failing(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("la base de datos no responde")

    monkeypatch.setattr(repository, "log_agent_read", failing)
    response = mcp.call("resumen_anio", {"anio": 2026}, mcp.token(mcp.cast.alicia))
    result = result_of(response)
    assert result["isError"] is True and result["structuredContent"]["code"] == "internal"
    assert (
        "Estudio Norte" not in response.text and "1572000" not in response.text and "structuredContent" in response.text
    )
    assert audit(mcp.cast.alicia) == []


def test_the_audit_fails_closed_when_the_database_function_rejects_the_row(mcp: McpApi, audit: Audit) -> None:
    """Un fallo real de `app.log_agent_read`: la herramienta pasa el circuito pero la función rechaza el nombre y no se entrega nada."""
    mcp.serve({"resumen_anio": valid_summary})
    service = mcp.app.state.mcp_service
    original = service._record  # noqa: SLF001 - se fuerza una herramienta fuera de la lista cerrada de la función

    def tampered(claims: Any, entry: Any) -> bool:
        return bool(original(claims, type(entry)("herramienta_inventada", entry.params, entry.ok, entry.duration_ms)))

    service._record = tampered  # noqa: SLF001
    response = mcp.call("resumen_anio", {"anio": 2026}, mcp.token(mcp.cast.alicia))
    assert result_of(response)["structuredContent"]["code"] == "internal"
    assert "Estudio Norte" not in response.text
    assert audit(mcp.cast.alicia) == []


def test_the_agent_reads_do_not_appear_in_what_the_gestor_or_the_admin_see(
    mcp: McpApi, audit: Audit, app_pool: Pool, cast: Cast
) -> None:
    mcp.serve({"resumen_anio": valid_summary})
    apply_scenario(app_pool, cast, "active")  # Gina es gestora de Alicia
    assert result_of(mcp.call("resumen_anio", {"anio": 2026}, mcp.token(cast.alicia)))["isError"] is False
    assert len(audit(cast.alicia)) == 1

    mine = mcp.web("GET", "/api/gestor/actividad", cast.alicia)  # «Qué ha consultado tu gestor»
    assert mine.status_code == 200
    assert "agent.tool_called" not in mine.text and "resumen_anio" not in mine.text and "mcp_tool" not in mine.text
    admins = mcp.web("GET", "/api/admin/activity", cast.adan)
    assert admins.status_code == 200
    assert "agent.tool_called" not in admins.text and "resumen_anio" not in admins.text
    # Gina no ve las filas de Alicia con categoría `data` ni por la RLS de `activity_log`.
    from tests.support import attempt

    sql = "select action from public.activity_log where action = 'agent.tool_called'"
    assert attempt(app_pool, cast.gina, sql).rows == [] and attempt(app_pool, cast.adan, sql).rows == []
