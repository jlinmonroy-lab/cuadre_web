"""SPEC-W-011 hito 5 · `resumen_mes` y `resumen_anio` con la aplicación REAL y la base de datos real (D-06 a D-09, AC-07, AC-10, AC-11 y AC-15).

Los datos son los de `story` de la contabilidad mensual (W-012): septiembre cerrado por el job de verdad, octubre terminado sin cerrar y noviembre en curso, con el reloj
fijo en el 13 de noviembre de 2026. Las cifras del MCP se comparan con las que devuelve la API de la web a la misma persona: son las de las pantallas.
"""

import json
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

import pytest
from psycopg import Connection
from psycopg.rows import DictRow

from tests.api.test_monthly_api import TODAY, story
from tests.clocks import FixedClock
from tests.jobs.test_cierre_mensual_job import bill
from tests.mcp.conftest import McpApi
from tests.quarters.conftest import standing_of
from tests.rls.invoices_support import made, ready, rectify
from tests.support import Cast, Person, Pool

SCOPE = {"national": "nacional", "eu": "ue", "non_eu": "fuera_ue"}
STATUS = {"closed": "cerrado", "in_progress": "en_curso", "pending": "en_curso"}
Audit = Callable[[Person], list[dict[str, Any]]]


def run(mcp: McpApi, person: Person, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    response = mcp.call(tool, arguments, mcp.token(person))
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()["result"]
    return result


def ok(result: dict[str, Any]) -> dict[str, Any]:
    assert result["isError"] is False, result
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    output: dict[str, Any] = result["structuredContent"]
    return output


def failure(result: dict[str, Any]) -> tuple[str, str]:
    assert result["isError"] is True, result
    return result["structuredContent"]["code"], result["structuredContent"]["message"]


def no_floats(value: Any) -> None:
    if isinstance(value, dict):
        for item in value.values():
            no_floats(item)
    elif isinstance(value, list):
        for item in value:
            no_floats(item)
    else:
        assert not isinstance(value, float), value


@pytest.fixture
def stored(mcp: McpApi, admin: Connection[DictRow], app_pool: Pool, service_pool: Pool, cast: Cast) -> Cast:
    mcp.use_clock(FixedClock(TODAY))
    story(admin, app_pool, service_pool, cast.alicia)
    return cast


# --- resumen_mes -------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("month", [9, 10, 11])
def test_the_month_summary_equals_the_monthly_screen(mcp: McpApi, stored: Cast, month: int) -> None:
    screen = mcp.web("GET", f"/api/monthly-closings/2026/{month}", stored.alicia).json()
    out = ok(run(mcp, stored.alicia, "resumen_mes", {"anio": 2026, "mes": month}))
    assert (out["anio"], out["mes"], out["estado"]) == (2026, month, STATUS[screen["status"]])
    assert out["ingresos"] == {
        "nacional_cents": screen["national_cents"],
        "ue_cents": screen["eu_cents"],
        "fuera_ue_cents": screen["non_eu_cents"],
        "total_cents": screen["total_cents"],
    }
    assert (out["gastos_cents"], out["rendimiento_cents"]) == (screen["expenses_cents"], screen["result_cents"])
    assert (out["acumulado_anio_cents"], out["n_facturas"]) == (screen["ytd_cents"], screen["invoice_count"])
    assert out["por_cliente"] == [
        {"cliente": c["name"], "ambito": SCOPE[c["scope"]], "base_cents": c["base_cents"]} for c in screen["by_client"]
    ]
    assert (out["moneda"], out["as_of"]) == ("EUR", "2026-11-13T08:00:00Z")
    no_floats(out)


def test_the_three_kinds_of_month_with_the_story_figures(mcp: McpApi, stored: Cast) -> None:
    sep = ok(run(mcp, stored.alicia, "resumen_mes", {"anio": 2026, "mes": 9}))
    assert sep["estado"] == "cerrado"
    assert sep["ingresos"] == {
        "nacional_cents": 150_000,
        "ue_cents": 50_000,
        "fuera_ue_cents": 0,
        "total_cents": 200_000,
    }
    assert (sep["gastos_cents"], sep["rendimiento_cents"], sep["acumulado_anio_cents"], sep["n_facturas"]) == (
        10_000,
        190_000,
        200_000,
        2,
    )
    assert sorted(c["ambito"] for c in sep["por_cliente"]) == ["nacional", "ue"]
    oct_ = ok(run(mcp, stored.alicia, "resumen_mes", {"anio": 2026, "mes": 10}))
    assert (oct_["estado"], oct_["ingresos"]["total_cents"], oct_["acumulado_anio_cents"]) == (
        "en_curso",
        20_000,
        220_000,
    )
    nov = ok(run(mcp, stored.alicia, "resumen_mes", {"anio": 2026, "mes": 11}))
    assert (nov["estado"], nov["rendimiento_cents"], nov["acumulado_anio_cents"]) == ("en_curso", -3_000, 227_000)


@pytest.mark.parametrize(
    ("arguments", "code", "fragment"),
    [
        ({"anio": 2026, "mes": 12}, "invalid_params", "todavía no ha empezado"),
        ({"anio": 2027, "mes": 1}, "invalid_params", "todavía no ha empezado"),
        ({"anio": 2026, "mes": 13}, "invalid_params", "mes"),
        ({"anio": 2026, "mes": 0}, "invalid_params", "mes"),
        ({"anio": 1999, "mes": 1}, "invalid_params", "anio"),
        ({"anio": 2101, "mes": 1}, "invalid_params", "anio"),
        ({"anio": 2026}, "invalid_params", "mes"),
        ({"anio": 2026, "mes": "septiembre"}, "invalid_params", "mes"),
        ({"anio": 2026, "mes": 8}, "no_data", "actividad"),
    ],
)
def test_a_bad_or_empty_month_is_a_tool_error_the_model_can_understand(
    mcp: McpApi, stored: Cast, arguments: dict[str, Any], code: str, fragment: str
) -> None:
    got, message = failure(run(mcp, stored.alicia, "resumen_mes", arguments))
    assert got == code and fragment in message
    assert "septiembre" not in message and "1999" not in message


def test_a_month_without_any_document_inside_the_range_is_no_data(
    mcp: McpApi, admin: Connection[DictRow], app_pool: Pool, cast: Cast
) -> None:
    mcp.use_clock(FixedClock(TODAY))
    r = ready(admin, cast.beto)
    bill(app_pool, admin, cast.beto, r, "national", date(2026, 9, 3), 10_000)
    bill(app_pool, admin, cast.beto, r, "eu", date(2026, 11, 4), 5_000)
    assert ok(run(mcp, cast.beto, "resumen_mes", {"anio": 2026, "mes": 9}))["n_facturas"] == 1
    assert failure(run(mcp, cast.beto, "resumen_mes", {"anio": 2026, "mes": 10})) == (
        "no_data",
        "No hay facturas ni gastos en ese mes.",
    )
    assert ok(run(mcp, cast.beto, "resumen_mes", {"anio": 2026, "mes": 11}))["acumulado_anio_cents"] == 15_000


def test_a_month_with_only_a_rectifying_invoice_has_data(
    mcp: McpApi, admin: Connection[DictRow], app_pool: Pool, cast: Cast
) -> None:
    """Una rectificativa no cuenta como factura (`n_facturas`) pero mueve el importe del mes: no es un mes «sin documentos»."""
    mcp.use_clock(FixedClock(TODAY))
    r = ready(admin, cast.beto)
    original = bill(app_pool, admin, cast.beto, r, "national", date(2026, 9, 3), 100_000)
    out = rectify(
        app_pool,
        cast.beto,
        str(original),
        corrected=60_000,
        when=date(2026, 10, 5),
        standing=standing_of(admin, original),
        vat="21",
        irpf="15",
    )
    made(out)
    october = ok(run(mcp, cast.beto, "resumen_mes", {"anio": 2026, "mes": 10}))
    assert (october["ingresos"]["nacional_cents"], october["n_facturas"], october["estado"]) == (-40_000, 0, "en_curso")
    assert october["acumulado_anio_cents"] == 60_000 and october["por_cliente"][0]["base_cents"] == -40_000
    screen = mcp.web("GET", "/api/monthly-closings/2026/10", cast.beto).json()
    assert october["ingresos"]["total_cents"] == screen["total_cents"] == -40_000


def test_the_day_is_the_one_in_madrid_not_in_utc(mcp: McpApi, stored: Cast) -> None:
    # 23:30 UTC del 31 de diciembre ya es 1 de enero de 2027 en Madrid: ese mes ya ha empezado (sin documentos, pero válido).
    mcp.use_clock(FixedClock(datetime(2026, 12, 31, 23, 30, tzinfo=UTC)))
    assert failure(run(mcp, stored.alicia, "resumen_mes", {"anio": 2027, "mes": 1}))[0] == "no_data"
    # 22:30 UTC del 31 de diciembre son las 23:30 en Madrid: todavía es 2026.
    mcp.use_clock(FixedClock(datetime(2026, 12, 31, 22, 30, tzinfo=UTC)))
    assert failure(run(mcp, stored.alicia, "resumen_mes", {"anio": 2027, "mes": 1}))[0] == "invalid_params"


# --- resumen_anio ------------------------------------------------------------------------------------------------------------------


def test_the_year_summary_equals_the_totals_of_the_monthly_screen(mcp: McpApi, stored: Cast) -> None:
    screen = mcp.web("GET", "/api/monthly-closings?year=2026", stored.alicia).json()
    out = ok(run(mcp, stored.alicia, "resumen_anio", {"anio": 2026}))
    totals = screen["totals"]
    assert (out["anio"], out["mes"], out["estado"]) == (2026, None, None)
    assert out["ingresos"] == {
        "nacional_cents": totals["national_cents"],
        "ue_cents": totals["eu_cents"],
        "fuera_ue_cents": totals["non_eu_cents"],
        "total_cents": totals["total_cents"],
    }
    assert (out["gastos_cents"], out["n_facturas"]) == (totals["expenses_cents"], totals["invoice_count"])
    assert out["rendimiento_cents"] == totals["total_cents"] - totals["expenses_cents"]
    assert out["acumulado_anio_cents"] == totals["total_cents"] == screen["months"][-1]["ytd_cents"]
    assert (out["ingresos"]["total_cents"], out["gastos_cents"], out["rendimiento_cents"]) == (227_000, 20_000, 207_000)
    assert (out["moneda"], out["as_of"]) == ("EUR", "2026-11-13T08:00:00Z")
    no_floats(out)


def test_the_year_clients_add_up_the_months_by_client_and_scope(mcp: McpApi, stored: Cast) -> None:
    out = ok(run(mcp, stored.alicia, "resumen_anio", {"anio": 2026}))
    months = [mcp.web("GET", f"/api/monthly-closings/2026/{m}", stored.alicia).json() for m in (9, 10, 11)]
    expected: dict[tuple[str, str], int] = {}
    for month in months:
        for client in month["by_client"]:
            key = (client["client_id"], client["scope"])
            expected[key] = expected.get(key, 0) + client["base_cents"]
    assert sorted(c["base_cents"] for c in out["por_cliente"]) == sorted(expected.values())
    assert [c["base_cents"] for c in out["por_cliente"]] == sorted(
        (c["base_cents"] for c in out["por_cliente"]), reverse=True
    )
    assert sum(c["base_cents"] for c in out["por_cliente"]) == out["ingresos"]["total_cents"]
    by_scope = {
        s: sum(c["base_cents"] for c in out["por_cliente"] if c["ambito"] == s) for s in ("nacional", "ue", "fuera_ue")
    }
    assert by_scope == {"nacional": 170_000, "ue": 50_000, "fuera_ue": 7_000}


@pytest.mark.parametrize(
    ("arguments", "code"),
    [
        ({"anio": 2025}, "no_data"),
        ({"anio": 2027}, "invalid_params"),
        ({"anio": 1999}, "invalid_params"),
        ({}, "invalid_params"),
    ],
)
def test_a_year_without_activity_or_not_valid_is_a_tool_error(
    mcp: McpApi, stored: Cast, arguments: dict[str, Any], code: str
) -> None:
    assert failure(run(mcp, stored.alicia, "resumen_anio", arguments))[0] == code


# --- Aislamiento y auditoría -------------------------------------------------------------------------------------------------------


def test_one_person_never_gets_the_figures_of_another(mcp: McpApi, stored: Cast) -> None:
    mine = ok(run(mcp, stored.alicia, "resumen_anio", {"anio": 2026}))
    names = {c["cliente"] for c in mine["por_cliente"]}
    assert names
    for tool, arguments in (("resumen_mes", {"anio": 2026, "mes": 9}), ("resumen_anio", {"anio": 2026})):
        response = mcp.call(tool, arguments, mcp.token(stored.beto))
        assert failure(response.json()["result"])[0] == "no_data"
        assert (
            not any(name in response.text for name in names)
            and "200000" not in response.text
            and "150000" not in response.text
        )


def test_the_calls_are_audited_with_the_period_and_nothing_else(mcp: McpApi, stored: Cast, audit: Audit) -> None:
    run(mcp, stored.alicia, "resumen_mes", {"anio": 2026, "mes": 9})
    run(mcp, stored.alicia, "resumen_anio", {"anio": 2026})
    run(mcp, stored.alicia, "resumen_mes", {"anio": 2026, "mes": 12})  # fallida
    rows = audit(stored.alicia)
    assert [(r["entity_id"], r["metadata"]["params"], r["metadata"]["ok"]) for r in rows] == [
        ("resumen_mes", {"anio": 2026, "mes": 9}, True),
        ("resumen_anio", {"anio": 2026}, True),
        ("resumen_mes", {"anio": 2026, "mes": 12}, False),
    ]


def test_an_error_of_a_service_that_the_tool_does_not_know_is_internal_without_its_text(
    mcp: McpApi, stored: Cast, monkeypatch: pytest.MonkeyPatch
) -> None:
    from cuadre.closing.service import MonthlyClosingService
    from cuadre.core.errors import ProblemError

    def boom(*_: Any, **__: Any) -> Any:
        raise ProblemError(500, "algo_nuevo", "Título", "detalle-secreto con datos de la persona")

    monkeypatch.setattr(MonthlyClosingService, "month_on", boom)
    response = mcp.call("resumen_mes", {"anio": 2026, "mes": 9}, mcp.token(stored.alicia))
    code, message = failure(response.json()["result"])
    assert code == "internal" and "detalle-secreto" not in response.text and "Inténtalo de nuevo" in message
