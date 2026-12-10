"""SPEC-W-011 hito 6 · `gastos_por_categoria` con la aplicación REAL y la base de datos real (D-07 a D-09, AC-14, AC-15 y AC-16).

Se siembran gastos de varias categorías (de documento y manuales, con IVA y con retención) y uno anulado, y se piden por año, por mes y por trimestre con el reloj fijo en el 13 de noviembre de 2026.
El oráculo de las sumas es la propia base de datos; los nombres en español son los de `cuadre.validators.categories`, la única fuente.
"""

import json
from datetime import date
from typing import Any

import pytest
from psycopg import Connection
from psycopg.rows import DictRow

from cuadre.validators.categories import LABELS, ExpenseCategory
from tests.api.test_monthly_api import TODAY
from tests.clocks import FixedClock
from tests.jobs.test_cierre_mensual_job import spend
from tests.mcp.conftest import McpApi
from tests.rls.expenses_support import insert, manual
from tests.support import Cast, Person, Pool

SOFTWARE = LABELS[ExpenseCategory.software]
UTILITIES = LABELS[ExpenseCategory.utilities]
SUPPLIES = LABELS[ExpenseCategory.supplies]
ADVISORY = LABELS[ExpenseCategory.advisory]
FEE = LABELS[ExpenseCategory.self_employed_fee]


def ask(mcp: McpApi, person: Person, **arguments: Any) -> dict[str, Any]:
    response = mcp.call("gastos_por_categoria", arguments, mcp.token(person))
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()["result"]
    assert result["isError"] is False, result
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    output: dict[str, Any] = result["structuredContent"]
    return output


def failure(mcp: McpApi, person: Person, **arguments: Any) -> tuple[str, str]:
    result = mcp.call("gastos_por_categoria", arguments, mcp.token(person)).json()["result"]
    assert result["isError"] is True, result
    return result["structuredContent"]["code"], result["structuredContent"]["message"]


def rows(out: dict[str, Any]) -> dict[str, tuple[int, int, int, int]]:
    return {c["categoria"]: (c["base_cents"], c["iva_cents"], c["total_cents"], c["n"]) for c in out["categorias"]}


def expense(
    admin: Connection[DictRow],
    pool: Pool,
    person: Person,
    day: date,
    name: str,
    category: str,
    *,
    base: int = 10_000,
    vat: int = 2_100,
    withholding: int = 0,
    **over: Any,
) -> None:
    """Un gasto de documento coherente (las líneas suman la base y el IVA, como exige la base de datos)."""
    lines = [{"vat_rate": "21", "base_cents": base, "vat_cents": vat}]
    spend(
        admin,
        pool,
        person,
        day,
        name=name,
        category=category,
        base=base,
        vat=vat,
        withholding=withholding,
        total=base + vat - withholding,
        lines=lines,
        **over,
    )


@pytest.fixture
def expenses(mcp: McpApi, admin: Connection[DictRow], app_pool: Pool, cast: Cast) -> Cast:
    mcp.use_clock(FixedClock(TODAY))
    person = cast.alicia
    expense(admin, app_pool, person, date(2026, 9, 5), "Software Uno", "software")
    expense(admin, app_pool, person, date(2026, 8, 20), "Software Dos", "software", base=5_000, vat=1_050)
    expense(admin, app_pool, person, date(2026, 7, 15), "Luz y gas", "utilities", base=8_000, vat=1_680)
    expense(admin, app_pool, person, date(2026, 10, 3), "Papelería", "supplies", base=3_000, vat=630)
    expense(
        admin, app_pool, person, date(2026, 10, 10), "Gestoría", "advisory", base=20_000, vat=4_200, withholding=3_000
    )
    expense(admin, app_pool, person, date(2026, 11, 3), "Software Tres", "software")
    insert(admin, manual(person, date=date(2026, 11, 1), name="Cuota de autónomos", category="self_employed_fee"))
    expense(admin, app_pool, person, date(2026, 9, 6), "Anulado", "software", voided=TODAY)
    return cast


def test_the_year_by_category_with_base_vat_total_and_count_ordered_by_total(
    mcp: McpApi, expenses: Cast, admin: Connection[DictRow]
) -> None:
    out = ask(mcp, expenses.alicia, anio=2026)
    assert (out["anio"], out["mes"], out["trimestre"]) == (2026, None, None)
    assert [c["categoria"] for c in out["categorias"]] == [
        SOFTWARE,
        FEE,
        ADVISORY,
        UTILITIES,
        SUPPLIES,
    ]  # de más a menos total
    assert rows(out) == {
        SOFTWARE: (25_000, 5_250, 30_250, 3),
        FEE: (29_400, 0, 29_400, 1),
        ADVISORY: (20_000, 4_200, 21_200, 1),
        UTILITIES: (8_000, 1_680, 9_680, 1),
        SUPPLIES: (3_000, 630, 3_630, 1),
    }
    total = out["total"]
    assert (total["n"], total["base_cents"], total["iva_cents"], total["retencion_cents"], total["total_cents"]) == (
        7,
        85_400,
        11_760,
        3_000,
        94_160,
    )
    assert total["n"] == sum(c["n"] for c in out["categorias"]) and total["base_cents"] == sum(
        c["base_cents"] for c in out["categorias"]
    )
    assert total["total_cents"] == sum(c["total_cents"] for c in out["categorias"])
    oracle = admin.execute(
        "select count(*) as n, sum(base_cents) as base, sum(vat_cents) as vat, sum(withholding_cents) as ret, sum(total_cents) as total "
        "from public.expenses where owner_id = %s and voided_at is null",
        (expenses.alicia.id,),
    ).fetchone()
    assert oracle is not None
    assert (total["n"], total["base_cents"], total["iva_cents"], total["retencion_cents"], total["total_cents"]) == (
        oracle["n"],
        oracle["base"],
        oracle["vat"],
        oracle["ret"],
        oracle["total"],
    )
    assert (out["moneda"], out["as_of"]) == ("EUR", "2026-11-13T08:00:00Z")


def test_the_names_are_in_spanish_and_come_from_the_single_source(mcp: McpApi, expenses: Cast) -> None:
    names = {c["categoria"] for c in ask(mcp, expenses.alicia, anio=2026)["categorias"]}
    assert names <= set(LABELS.values()) and names.isdisjoint(
        {"software", "utilities", "supplies", "advisory", "self_employed_fee"} - set(LABELS.values())
    )
    assert all(n[0].isupper() for n in names)


def test_a_voided_expense_does_not_count(mcp: McpApi, expenses: Cast) -> None:
    september = ask(mcp, expenses.alicia, anio=2026, mes=9)
    assert rows(september) == {SOFTWARE: (10_000, 2_100, 12_100, 1)}  # el anulado del día 6 no cuenta
    assert september["total"]["n"] == 1


def test_a_month_a_quarter_and_the_year_split_the_same_data(mcp: McpApi, expenses: Cast) -> None:
    august = ask(mcp, expenses.alicia, anio=2026, mes=8)
    assert (august["mes"], august["trimestre"], rows(august)) == (8, None, {SOFTWARE: (5_000, 1_050, 6_050, 1)})
    third = ask(mcp, expenses.alicia, anio=2026, trimestre=3)
    assert (third["mes"], third["trimestre"]) == (None, 3)
    assert rows(third) == {SOFTWARE: (15_000, 3_150, 18_150, 2), UTILITIES: (8_000, 1_680, 9_680, 1)}
    assert third["total"]["n"] == 3 and third["total"]["total_cents"] == 27_830
    fourth = ask(mcp, expenses.alicia, anio=2026, trimestre=4)  # el trimestre en curso es válido
    assert rows(fourth) == {
        SOFTWARE: (10_000, 2_100, 12_100, 1), FEE: (29_400, 0, 29_400, 1), ADVISORY: (20_000, 4_200, 21_200, 1), SUPPLIES: (3_000, 630, 3_630, 1),
    }  # fmt: skip
    year = ask(mcp, expenses.alicia, anio=2026)
    quarters = [ask(mcp, expenses.alicia, anio=2026, trimestre=q) for q in (3, 4)]
    assert year["total"]["n"] == sum(q["total"]["n"] for q in quarters) and year["total"]["total_cents"] == sum(
        q["total"]["total_cents"] for q in quarters
    )


def test_the_withholding_is_only_in_the_total_and_the_vat_is_the_input_vat(mcp: McpApi, expenses: Cast) -> None:
    october = ask(mcp, expenses.alicia, anio=2026, mes=10)
    assert rows(october) == {ADVISORY: (20_000, 4_200, 21_200, 1), SUPPLIES: (3_000, 630, 3_630, 1)}
    assert october["total"]["retencion_cents"] == 3_000
    advisory = next(c for c in october["categorias"] if c["categoria"] == ADVISORY)
    assert (
        advisory["total_cents"] == advisory["base_cents"] + advisory["iva_cents"] - october["total"]["retencion_cents"]
    )


@pytest.mark.parametrize(
    ("arguments", "code", "fragment"),
    [
        ({"anio": 2026, "mes": 12}, "invalid_params", "todavía no ha empezado"),
        ({"anio": 2027}, "invalid_params", "todavía no ha empezado"),
        ({"anio": 2026, "trimestre": 5}, "invalid_params", "trimestre"),
        ({"anio": 2026, "mes": 13}, "invalid_params", "mes"),
        ({"anio": 2026, "mes": 0}, "invalid_params", "mes"),
        ({"anio": 1999}, "invalid_params", "anio"),
        ({"anio": 2026, "mes": 9, "trimestre": 3}, "invalid_params", "combinación"),
        ({"mes": 3}, "invalid_params", "anio"),
        ({"anio": "este año"}, "invalid_params", "anio"),
        ({"anio": 2025}, "no_data", "No hay gastos"),
        ({"anio": 2026, "mes": 2}, "no_data", "No hay gastos"),
        ({"anio": 2026, "trimestre": 1}, "no_data", "No hay gastos"),
    ],
)
def test_a_bad_future_or_empty_period_is_a_tool_error_the_model_can_understand(
    mcp: McpApi, expenses: Cast, arguments: dict[str, Any], code: str, fragment: str
) -> None:
    got, message = failure(mcp, expenses.alicia, **arguments)
    assert got == code and fragment in message
    assert "este año" not in message and "1999" not in message


def test_the_day_is_the_one_in_madrid(mcp: McpApi, expenses: Cast, admin: Connection[DictRow], app_pool: Pool) -> None:
    from datetime import UTC, datetime

    expense(admin, app_pool, expenses.alicia, date(2027, 1, 1), "Primer gasto de 2027", "software")
    mcp.use_clock(FixedClock(datetime(2026, 12, 31, 23, 30, tzinfo=UTC)))  # 1 de enero de 2027 en Madrid
    assert ask(mcp, expenses.alicia, anio=2027, mes=1)["total"]["n"] == 1
    mcp.use_clock(FixedClock(datetime(2026, 12, 31, 22, 30, tzinfo=UTC)))  # todavía 31 de diciembre
    assert failure(mcp, expenses.alicia, anio=2027, mes=1)[0] == "invalid_params"


def test_one_person_never_gets_the_expenses_of_another(mcp: McpApi, expenses: Cast) -> None:
    response = mcp.call("gastos_por_categoria", {"anio": 2026}, mcp.token(expenses.beto))
    result = response.json()["result"]
    assert result["isError"] is True and result["structuredContent"]["code"] == "no_data"
    assert "30250" not in response.text and SOFTWARE not in response.text


def test_the_call_is_audited_with_the_period_and_nothing_else(mcp: McpApi, expenses: Cast, audit: Any) -> None:
    ask(mcp, expenses.alicia, anio=2026, trimestre=3)
    row = audit(expenses.alicia)[-1]
    assert (row["entity_id"], row["metadata"]["params"], row["metadata"]["ok"]) == (
        "gastos_por_categoria",
        {"anio": 2026, "trimestre": 3},
        True,
    )
