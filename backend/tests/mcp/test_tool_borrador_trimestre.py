"""SPEC-W-011 hito 5 · `borrador_trimestre` con la aplicación REAL y la base de datos real (D-06 a D-09, AC-12, AC-13, AC-15 y AC-16).

Los cinco trimestres de SPEC-W-008 B.1 y los cinco ejercicios de SPEC-W-009 B.1 están sembrados con las funciones de la base (`tests/quarters/conftest.py`). Cada casilla del
MCP se compara con lo calculado a mano en esas specs y con lo que devuelve la API de la web a la misma persona (`GET /api/tax/303` y `/api/tax/130`): son las pantallas.
"""

# ruff: noqa: F811 - los fixtures `seeded` se importan de otro conftest y se piden por nombre
import json
from datetime import UTC, date, datetime
from typing import Any

import pytest
from psycopg import Connection
from psycopg.rows import DictRow

from tests.agents.support import captured_logs, rendered
from tests.clocks import FixedClock
from tests.mcp.conftest import McpApi
from tests.quarters.conftest import Seeded, seeded, seeded_130  # noqa: F401 - fixtures de otro conftest
from tests.rls.expenses_support import insert, params
from tests.support import Pool, make_cast, new_document
from tests.tax.test_modelo_130_cases import CASES as CASES_130
from tests.tax.test_modelo_303_cases import CASES, EXPECTED_ITEMS

KIND = {"invoice": "emitida", "expense": "gasto"}
RESULT_303 = {"a_ingresar": "a_ingresar", "a_compensar": "a_compensar", "a_cero": "cero", "sin_actividad": "cero"}
RESULT_130 = {"a_ingresar": "a_ingresar", "nada_que_ingresar": "cero", "sin_actividad": "cero"}
CODES_303 = ["01", "03", "04", "06", "07", "09", "27", "28", "29", "45", "46", "59", "120"]
CODES_130 = ["01", "02", "03", "04", "05", "06", "07"]


def at(day: str) -> FixedClock:
    return FixedClock(datetime.fromisoformat(day).replace(hour=12, tzinfo=UTC))


def run(mcp: McpApi, person: Any, arguments: dict[str, Any]) -> dict[str, Any]:
    response = mcp.call("borrador_trimestre", arguments, mcp.token(person))
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()["result"]
    return result


def draft(mcp: McpApi, person: Any, **arguments: Any) -> dict[str, Any]:
    result = run(mcp, person, arguments)
    assert result["isError"] is False, result
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    output: dict[str, Any] = result["structuredContent"]
    return output


def failure(result: dict[str, Any]) -> tuple[str, str]:
    assert result["isError"] is True, result
    return result["structuredContent"]["code"], result["structuredContent"]["message"]


def screen(mcp: McpApi, person: Any, modelo: str, year: int, quarter: int) -> dict[str, Any]:
    response = mcp.web("GET", f"/api/tax/{modelo}?year={year}&quarter={quarter}", person)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def no_floats(value: Any) -> None:
    if isinstance(value, dict):
        for item in value.values():
            no_floats(item)
    elif isinstance(value, list):
        for item in value:
            no_floats(item)
    else:
        assert not isinstance(value, float), value


# --- AC-12 · El 303 ----------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("case", CASES["trimestres"], ids=[t["caso"] for t in CASES["trimestres"]])
def test_the_303_boxes_are_the_hand_calculated_ones_with_their_documents(
    mcp: McpApi,
    seeded: Seeded,
    admin: Connection[DictRow],
    case: dict[str, Any],
) -> None:
    mcp.use_clock(at("2026-06-01"))
    person = seeded.cast.alicia
    out = draft(mcp, person, anio=case["anio"], trimestre=case["trimestre"], modelo="303")
    (model,) = out["modelos"]
    assert model["modelo"] == "303" and [c["casilla"] for c in model["casillas"]] == CODES_303
    assert {c["casilla"]: c["importe_cents"] for c in model["casillas"]} == case["casillas"]

    result = case["casillas"]["46"]
    kind = RESULT_303[case["resultado"]]
    assert (model["resultado_cents"], model["resultado_tipo"]) == (
        (0, "cero") if kind == "cero" else (abs(result), kind)
    )

    web = screen(mcp, person, "303", case["anio"], case["trimestre"])
    kinds = {i["id"]: i["kind"] for box in web["boxes"] for i in box["items"]}
    labels = {i["id"]: i["label"] for box in web["boxes"] for i in box["items"]}
    expected = EXPECTED_ITEMS[case["caso"]]
    for casilla in model["casillas"]:
        assert [seeded.from_db[f["id"]] for f in casilla["facturas"]] == expected.get(casilla["casilla"], []), casilla[
            "casilla"
        ]
        for doc in casilla["facturas"]:
            assert doc["tipo"] == KIND[kinds[doc["id"]]]
            if doc["tipo"] == "emitida":
                row = admin.execute("select client_name from public.invoices where id = %s", (doc["id"],)).fetchone()
                assert (
                    row is not None and doc["contraparte"] == row["client_name"] and doc["numero"] == labels[doc["id"]]
                )
            else:
                row = admin.execute(
                    "select invoice_number, supplier_name from public.expenses where id = %s", (doc["id"],)
                ).fetchone()
                assert row is not None and doc["contraparte"] == row["supplier_name"] == labels[doc["id"]]
                assert doc["numero"] == row["invoice_number"]
    assert (out["anio"], out["trimestre"]) == (case["anio"], case["trimestre"])
    assert (
        out["plazo_presentacion"] == web["deadline"] and out["orientativo"] is True and out["aviso"] == web["notes"][0]
    )
    assert (out["moneda"], out["as_of"]) == ("EUR", "2026-06-01T12:00:00Z")
    no_floats(out)


def test_a_303_with_a_rectifying_invoice_lists_it_as_an_invoice_with_its_number(
    mcp: McpApi, seeded: Seeded, admin: Connection[DictRow]
) -> None:
    mcp.use_clock(at("2026-06-01"))
    rows = admin.execute(
        "select id, issue_date from public.invoices where owner_id = %s and rectifies_id is not null order by issue_date",
        (seeded.cast.alicia.id,),
    ).fetchall()
    assert rows, "la siembra de B.1 tiene rectificativas"
    row = rows[0]
    quarter = (row["issue_date"].month - 1) // 3 + 1
    out = draft(mcp, seeded.cast.alicia, anio=row["issue_date"].year, trimestre=quarter, modelo="303")
    refs = {f["id"]: f for c in out["modelos"][0]["casillas"] for f in c["facturas"]}
    assert str(row["id"]) in refs and refs[str(row["id"])]["tipo"] == "emitida" and refs[str(row["id"])]["numero"]


# --- AC-12 · El 130 y los dos modelos -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("case", CASES_130["ejercicios"], ids=[t["caso"] for t in CASES_130["ejercicios"]])
def test_the_130_boxes_are_the_hand_calculated_ones_without_the_previous_quarters(
    mcp: McpApi, seeded_130: Seeded, case: dict[str, Any]
) -> None:
    mcp.use_clock(at("2026-06-01"))
    person = seeded_130.cast.alicia
    out = draft(mcp, person, anio=case["anio"], trimestre=case["trimestre"], modelo="130")
    (model,) = out["modelos"]
    assert model["modelo"] == "130" and [c["casilla"] for c in model["casillas"]] == CODES_130
    assert {c["casilla"]: c["importe_cents"] for c in model["casillas"]} == case["casillas"]
    kind = RESULT_130[case["resultado"]]
    assert (model["resultado_cents"], model["resultado_tipo"]) == (
        (0, "cero") if kind == "cero" else (abs(case["casillas"]["07"]), kind)
    )

    web = screen(mcp, person, "130", case["anio"], case["trimestre"])
    for casilla, box in zip(model["casillas"], web["boxes"], strict=True):
        documents = [
            i for i in box["items"] if i["kind"] != "quarter"
        ]  # un trimestre anterior (casilla 05) no es un documento
        assert [f["id"] for f in casilla["facturas"]] == [i["id"] for i in documents], casilla["casilla"]
        assert [f["tipo"] for f in casilla["facturas"]] == [KIND[i["kind"]] for i in documents]
    assert out["plazo_presentacion"] == web["deadline"] and out["aviso"] == web["notes"][0]
    no_floats(out)


def test_both_models_come_in_the_order_303_then_130_and_equal_each_one_alone(mcp: McpApi, seeded: Seeded) -> None:
    mcp.use_clock(at("2026-06-01"))
    person = seeded.cast.alicia
    both = draft(mcp, person, anio=2025, trimestre=2)
    assert [m["modelo"] for m in both["modelos"]] == ["303", "130"]
    only303 = draft(mcp, person, anio=2025, trimestre=2, modelo="303")
    only130 = draft(mcp, person, anio=2025, trimestre=2, modelo="130")
    assert both["modelos"] == only303["modelos"] + only130["modelos"]
    assert both["plazo_presentacion"] == only303["plazo_presentacion"] == "2025-07-20"
    assert draft(mcp, person, anio=2025, trimestre=2, modelo="ambos") == both


def test_a_quarter_without_activity_is_a_draft_with_result_cero_not_an_error(mcp: McpApi) -> None:
    mcp.use_clock(at("2026-09-01"))
    out = draft(mcp, mcp.cast.beto, anio=2026, trimestre=2)  # una persona sin ningún documento
    models = {m["modelo"]: m for m in out["modelos"]}
    assert len(models["303"]["casillas"]) == 13 and len(models["130"]["casillas"]) == 7
    for model in models.values():
        assert (model["resultado_cents"], model["resultado_tipo"]) == (0, "cero")
        assert all(c["importe_cents"] == 0 and c["facturas"] == [] for c in model["casillas"])
    assert out["orientativo"] is True


def test_the_130_of_a_quarter_without_documents_still_accumulates_the_year(mcp: McpApi, seeded: Seeded) -> None:
    mcp.use_clock(at("2026-09-01"))
    out = draft(
        mcp, seeded.cast.alicia, anio=2026, trimestre=2, modelo="130"
    )  # no hay nada en el T2, pero el 130 suma desde enero
    web = screen(mcp, seeded.cast.alicia, "130", 2026, 2)
    assert out["modelos"][0]["resultado_cents"] == abs(web["result_cents"]) and web["result_cents"] != 0


# --- AC-13 · Los casos límite ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("arguments", "fragment"),
    [
        ({"anio": 2026, "trimestre": 3}, "todavía no ha empezado"),
        ({"anio": 2027, "trimestre": 1}, "todavía no ha empezado"),
        ({"anio": 2025, "trimestre": 5}, "trimestre"),
        ({"anio": 2025, "trimestre": 0}, "trimestre"),
        ({"anio": 1999, "trimestre": 1}, "anio"),
        ({"anio": 2025, "trimestre": 1, "modelo": "999"}, "modelo"),
        ({"anio": 2025}, "trimestre"),
        ({"trimestre": 1}, "anio"),
    ],
)
def test_a_future_or_invalid_quarter_is_a_tool_error_that_names_the_problem(
    mcp: McpApi, seeded: Seeded, arguments: dict[str, Any], fragment: str
) -> None:
    mcp.use_clock(at("2026-06-01"))
    code, message = failure(run(mcp, seeded.cast.alicia, arguments))
    assert code == "invalid_params" and fragment in message
    assert "999" not in message and "1999" not in message


def test_a_quarter_with_too_many_documents_is_invalid_params_for_each_model(
    mcp: McpApi, seeded: Seeded, monkeypatch: pytest.MonkeyPatch
) -> None:
    mcp.use_clock(at("2026-06-01"))
    monkeypatch.setattr(
        "cuadre.tax.modelo_303.QUARTER_MAX_DOCUMENTS", 5
    )  # el primer trimestre de 2025 tiene 6 facturas
    monkeypatch.setattr("cuadre.tax.modelo_130.YEAR_MAX_DOCUMENTS", 5)
    for modelo in ("303", "130", "ambos"):
        code, message = failure(run(mcp, seeded.cast.alicia, {"anio": 2025, "trimestre": 1, "modelo": modelo}))
        assert (code, "demasiados documentos" in message) == ("invalid_params", True)


def test_a_corrupt_vat_rate_is_internal_without_data_and_with_no_amount_in_the_log(
    mcp: McpApi, admin: Connection[DictRow], app_pool: Pool
) -> None:
    mcp.use_clock(at("2026-06-01"))
    person = make_cast(admin).alicia
    bad = [{"vat_rate": "veintiuno", "base_cents": 4_747_474, "vat_cents": 996_970}]
    insert(
        admin,
        params(person, new_document(app_pool, person), date=date(2025, 5, 6), name="Proveedor Reservado 5519", lines=bad,
               base=4_747_474, vat=996_970, total=5_744_444, deductible=False, number="C-1"),
    )  # fmt: skip
    with captured_logs("cuadre") as records:
        response = mcp.call("borrador_trimestre", {"anio": 2025, "trimestre": 2, "modelo": "303"}, mcp.token(person))
    code, message = failure(response.json()["result"])
    assert code == "internal" and "dato que no se puede leer" in message
    seen = response.text + rendered(records)
    for secret in ("veintiuno", "Proveedor Reservado", "4747474", "996970", "5744444"):
        assert secret not in seen


# --- Aislamiento y auditoría -------------------------------------------------------------------------------------------------------


def test_one_person_never_gets_the_documents_of_another(mcp: McpApi, seeded: Seeded) -> None:
    mcp.use_clock(at("2026-06-01"))
    mine = draft(mcp, seeded.cast.alicia, anio=2025, trimestre=2)
    ids = {f["id"] for model in mine["modelos"] for c in model["casillas"] for f in c["facturas"]}
    assert ids
    other = mcp.call("borrador_trimestre", {"anio": 2025, "trimestre": 2}, mcp.token(seeded.cast.beto))
    body = other.json()["result"]
    assert body["isError"] is False
    assert not any(i in other.text for i in ids)
    assert all(
        c["importe_cents"] == 0 and c["facturas"] == []
        for m in body["structuredContent"]["modelos"]
        for c in m["casillas"]
        if c["casilla"] != "05"
    )


def test_the_call_is_audited_with_the_period_and_the_model_and_no_figures(
    mcp: McpApi, seeded: Seeded, audit: Any
) -> None:
    mcp.use_clock(at("2026-06-01"))
    draft(mcp, seeded.cast.alicia, anio=2025, trimestre=2, modelo="303")
    row = audit(seeded.cast.alicia)[
        -1
    ]  # la siembra es de todo el módulo: las pruebas anteriores también dejaron su rastro
    assert (row["entity_id"], row["metadata"]["params"], row["metadata"]["ok"]) == (
        "borrador_trimestre",
        {"anio": 2025, "trimestre": 2, "modelo": "303"},
        True,
    )
