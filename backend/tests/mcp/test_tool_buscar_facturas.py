"""SPEC-W-011 hito 6 · `buscar_facturas` con la aplicación REAL y la base de datos real (D-07 a D-09, AC-08, AC-09, AC-15 y AC-16).

Se siembran facturas emitidas (ordinarias, cobradas y pendientes, de los tres ámbitos, con nombres que llevan `%`, `_`, comillas y barras), una rectificativa y gastos (de documento y manuales,
uno anulado) y se comprueba cada filtro, el orden, el corte a `limite` con los totales de TODAS las coincidencias y los errores. El oráculo de las sumas es la propia base de datos.
"""

import json
from datetime import date
from typing import Any

import pytest
from psycopg import Connection
from psycopg.rows import DictRow

from tests.api.test_monthly_api import TODAY
from tests.clocks import FixedClock
from tests.jobs.test_cierre_mensual_job import spend
from tests.mcp.conftest import McpApi
from tests.quarters.conftest import standing_of
from tests.rls.expenses_support import insert, manual
from tests.rls.invoices_support import client, issue, made, ready, rectify
from tests.support import Cast, Person, Pool

PERCENT = "Estudio 100% Norte S.L."
NEAR_PERCENT = "Estudio 1000 Norte S.L."
UNDERSCORE = "Kreativ_Agentur GmbH"
QUOTES = 'O\'Brien \\ "Co" Ltd'


def search(mcp: McpApi, person: Person, **arguments: Any) -> dict[str, Any]:
    response = mcp.call("buscar_facturas", arguments, mcp.token(person))
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()["result"]
    assert result["isError"] is False, result
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    output: dict[str, Any] = result["structuredContent"]
    return output


def failure(mcp: McpApi, person: Person, **arguments: Any) -> tuple[str, str]:
    response = mcp.call("buscar_facturas", arguments, mcp.token(person))
    result = response.json()["result"]
    assert result["isError"] is True, result
    return result["structuredContent"]["code"], result["structuredContent"]["message"]


class Data:
    """Lo sembrado, con el id de cada documento para reconocerlo en las respuestas."""

    def __init__(self) -> None:
        self.ids: dict[str, str] = {}

    def __getitem__(self, key: str) -> str:
        return self.ids[key]


@pytest.fixture
def data(mcp: McpApi, admin: Connection[DictRow], app_pool: Pool, cast: Cast) -> Data:
    mcp.use_clock(FixedClock(TODAY))
    person = cast.alicia
    r = ready(admin, person)
    cid = {
        "percent": client(admin, person, "national", "business", name=PERCENT),
        "near": client(admin, person, "national", "business", name=NEAR_PERCENT),
        "under": client(admin, person, "eu", "business", name=UNDERSCORE),
        "quotes": client(admin, person, "non_eu", "business", name=QUOTES),
    }
    seeded = Data()

    def invoice(key: str, who: str, scope: str, when: date, base: int) -> None:
        out = issue(
            app_pool,
            person,
            cid[who],
            r.series,
            when=when,
            base=base,
            scope=scope,
            kind="business",
            vat="21" if scope == "national" else None,
        )
        seeded.ids[key] = str(made(out))

    invoice("I1", "percent", "national", date(2026, 9, 3), 150_000)
    invoice("I2", "under", "eu", date(2026, 9, 10), 50_000)
    invoice("I3", "quotes", "non_eu", date(2026, 10, 5), 20_000)
    invoice("I4", "near", "national", date(2026, 11, 4), 7_000)
    invoice("I5", "percent", "national", date(2026, 11, 6), 3_000)
    out = rectify(
        app_pool,
        person,
        seeded["I1"],
        corrected=100_000,
        when=date(2026, 10, 20),
        standing=standing_of(admin, seeded["I1"]),
        vat="21",
        irpf="15",
    )
    seeded.ids["R1"] = str(made(out))
    for key in ("I1", "I3"):  # cobradas; las demás, pendientes
        admin.execute("update public.invoices set paid_at = now() where id = %s", (seeded[key],))

    seeded.ids["E1"] = str(spend(admin, app_pool, person, date(2026, 9, 5), name="Papelería Sol", number="F-77"))
    seeded.ids["E2"] = str(
        spend(admin, app_pool, person, date(2026, 11, 3), name="Software Norte", category="software")
    )
    seeded.ids["E3"] = str(insert(admin, manual(person, date=date(2026, 10, 1), name="Cuota de autónomos")))
    spend(admin, app_pool, person, date(2026, 10, 2), name="Anulado SL", voided=TODAY)
    return seeded


def ids_of(out: dict[str, Any]) -> list[str]:
    return [item["id"] for item in out["items"]]


def keys_of(out: dict[str, Any], data: Data) -> list[str]:
    reverse = {v: k for k, v in data.ids.items()}
    return [reverse[i] for i in ids_of(out)]


# --- AC-08 · Sin filtros ---------------------------------------------------------------------------------------------------------


def test_everything_comes_by_date_descending_with_the_totals_of_all_matches(
    mcp: McpApi, data: Data, cast: Cast, admin: Connection[DictRow]
) -> None:
    out = search(mcp, cast.alicia, limite=50)
    assert keys_of(out, data) == [
        "I5",
        "I4",
        "E2",
        "R1",
        "I3",
        "E3",
        "I2",
        "E1",
        "I1",
    ]  # fecha descendente; el gasto anulado no sale
    assert out["truncado"] is False and (out["moneda"], out["as_of"]) == ("EUR", "2026-11-13T08:00:00Z")
    dates = [item["fecha"] for item in out["items"]]
    assert dates == sorted(dates, reverse=True)

    totals = out["totales_emitidas"]
    oracle = admin.execute(
        "select count(*) as n, sum(base_cents) as base, sum(vat_cents) as vat, sum(irpf_cents) as irpf, sum(total_cents) as total "
        "from public.invoices where owner_id = %s",
        (cast.alicia.id,),
    ).fetchone()
    assert oracle is not None
    assert (totals["n"], totals["base_cents"], totals["iva_cents"], totals["retencion_cents"], totals["total_cents"]) == (
        oracle["n"], oracle["base"], oracle["vat"], oracle["irpf"], oracle["total"],
    )  # fmt: skip
    assert totals["n"] == 6 and totals["base_cents"] == 150_000 + 50_000 + 20_000 + 7_000 + 3_000 - 50_000
    assert totals["total_cents"] == totals["base_cents"] + totals["iva_cents"] - totals["retencion_cents"]

    spent = out["totales_gastos"]
    expenses = admin.execute(
        "select count(*) as n, sum(base_cents) as base, sum(vat_cents) as vat, sum(withholding_cents) as ret, sum(total_cents) as total "
        "from public.expenses where owner_id = %s and voided_at is null",
        (cast.alicia.id,),
    ).fetchone()
    assert expenses is not None and spent["n"] == 3
    assert (spent["base_cents"], spent["iva_cents"], spent["retencion_cents"], spent["total_cents"]) == (
        expenses["base"],
        expenses["vat"],
        expenses["ret"],
        expenses["total"],
    )


def test_each_document_has_its_number_counterparty_scope_amounts_and_payment_state(
    mcp: McpApi, data: Data, cast: Cast
) -> None:
    items = {i["id"]: i for i in search(mcp, cast.alicia, limite=50)["items"]}
    i1, i2, i4, rect = items[data["I1"]], items[data["I2"]], items[data["I4"]], items[data["R1"]]
    assert (i1["tipo"], i1["contraparte"], i1["ambito"], i1["fecha"], i1["cobrada"]) == (
        "emitida",
        PERCENT,
        "nacional",
        "2026-09-03",
        True,
    )
    assert (i1["base_cents"], i1["iva_cents"], i1["retencion_cents"], i1["total_cents"]) == (
        150_000,
        31_500,
        22_500,
        159_000,
    )
    assert i1["numero"].startswith("2026-") and i1["numero"] != items[data["I4"]]["numero"]
    assert (i2["ambito"], i2["cobrada"], i2["iva_cents"]) == ("ue", False, 0)
    assert (i4["ambito"], i4["cobrada"]) == ("nacional", False)
    # la rectificativa es una emitida con importes en negativo, su propio número y sin estado de cobro
    assert (
        rect["tipo"] == "emitida"
        and rect["cobrada"] is None
        and rect["base_cents"] == -50_000
        and rect["numero"] != i1["numero"]
    )
    assert (
        rect["total_cents"] == rect["base_cents"] + rect["iva_cents"] - rect["retencion_cents"]
        and rect["ambito"] == "nacional"
    )


def test_the_expenses_have_no_scope_and_no_payment_state_and_their_supplier_and_number(
    mcp: McpApi, data: Data, cast: Cast
) -> None:
    items = {i["id"]: i for i in search(mcp, cast.alicia, limite=50, tipo="gasto")["items"]}
    e1, manual_expense = items[data["E1"]], items[data["E3"]]
    assert (e1["tipo"], e1["contraparte"], e1["numero"], e1["ambito"], e1["cobrada"]) == (
        "gasto",
        "Papelería Sol",
        "F-77",
        None,
        None,
    )
    assert (manual_expense["contraparte"], manual_expense["numero"], manual_expense["iva_cents"]) == (
        "Cuota de autónomos",
        None,
        0,
    )
    assert e1["total_cents"] == e1["base_cents"] + e1["iva_cents"] - e1["retencion_cents"]


# --- AC-08 · Cada filtro -----------------------------------------------------------------------------------------------------------


def test_the_type_decides_which_totals_exist(mcp: McpApi, data: Data, cast: Cast) -> None:
    emitted = search(mcp, cast.alicia, tipo="emitida", limite=50)
    assert keys_of(emitted, data) == ["I5", "I4", "R1", "I3", "I2", "I1"]
    assert emitted["totales_gastos"] is None and emitted["totales_emitidas"]["n"] == 6
    spent = search(mcp, cast.alicia, tipo="gasto", limite=50)
    assert keys_of(spent, data) == ["E2", "E3", "E1"]
    assert spent["totales_emitidas"] is None and spent["totales_gastos"]["n"] == 3


def test_the_date_range_is_inclusive_on_both_ends(mcp: McpApi, data: Data, cast: Cast) -> None:
    assert keys_of(search(mcp, cast.alicia, desde="2026-09-10", hasta="2026-09-10"), data) == ["I2"]
    assert keys_of(search(mcp, cast.alicia, desde="2026-09-03", hasta="2026-09-05"), data) == ["E1", "I1"]
    assert keys_of(search(mcp, cast.alicia, desde="2026-11-03"), data) == ["I5", "I4", "E2"]
    assert keys_of(search(mcp, cast.alicia, hasta="2026-09-04"), data) == ["I1"]
    one_day = search(mcp, cast.alicia, desde="2026-10-20", hasta="2026-10-20")
    assert keys_of(one_day, data) == ["R1"] and one_day["totales_gastos"]["n"] == 0


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "%",
            ["I5", "R1", "I1"],
        ),  # solo el cliente que lleva un «%» de verdad (con su rectificativa); con LIKE saldrían todos
        ("100%", ["I5", "R1", "I1"]),
        ("1000", ["I4"]),
        ("Kreativ_Agentur", ["I2"]),
        ("Kreativ_", ["I2"]),
        ("Kreat_v", []),  # con LIKE, «_» sería cualquier letra y saldría Kreativ_Agentur
        ("_", ["I2"]),
        ("O'Brien", ["I3"]),
        ("\\", ["I3"]),
        ('"Co"', ["I3"]),
        ("'", ["I3"]),
        ("estudio", ["I5", "I4", "R1", "I1"]),  # sin distinguir mayúsculas
        ("ESTUDIO 100%", ["I5", "R1", "I1"]),
        ("papelería", ["E1"]),
        ("norte", ["I5", "I4", "E2", "R1", "I1"]),  # el nombre de un cliente o de un proveedor
    ],
)
def test_the_client_text_is_searched_literally_without_case(
    mcp: McpApi, data: Data, cast: Cast, text: str, expected: list[str]
) -> None:
    out = search(mcp, cast.alicia, cliente=text, limite=50)
    assert keys_of(out, data) == expected


def test_the_client_text_is_trimmed_and_never_used_as_a_pattern(mcp: McpApi, data: Data, cast: Cast) -> None:
    assert keys_of(search(mcp, cast.alicia, cliente="  Kreativ_Agentur  "), data) == ["I2"]
    for text in ("%%", ".*", "[a-z]+", "Estudio%Norte", "a'; drop table public.invoices; --"):
        assert search(mcp, cast.alicia, cliente=text)["items"] == [], text


def test_scope_and_payment_state_only_match_ordinary_invoices_and_leave_out_expenses_and_rectifications(
    mcp: McpApi, data: Data, cast: Cast
) -> None:
    nacional = search(mcp, cast.alicia, ambito="nacional", limite=50)
    assert keys_of(nacional, data) == ["I5", "I4", "I1"]  # ni R1 (rectificativa) ni los gastos
    assert nacional["totales_gastos"] is None and nacional["totales_emitidas"]["n"] == 3
    assert keys_of(search(mcp, cast.alicia, ambito="ue"), data) == ["I2"]
    assert keys_of(search(mcp, cast.alicia, ambito="fuera_ue"), data) == ["I3"]
    assert keys_of(search(mcp, cast.alicia, estado_cobro="cobrada"), data) == ["I3", "I1"]
    pendiente = search(mcp, cast.alicia, estado_cobro="pendiente", limite=50)
    assert keys_of(pendiente, data) == ["I5", "I4", "I2"] and pendiente["totales_gastos"] is None
    assert keys_of(search(mcp, cast.alicia, ambito="nacional", estado_cobro="pendiente"), data) == ["I5", "I4"]
    assert keys_of(
        search(mcp, cast.alicia, tipo="emitida", ambito="nacional", cliente="100%", estado_cobro="cobrada"), data
    ) == ["I1"]


def test_every_filter_together_with_a_date_range(mcp: McpApi, data: Data, cast: Cast) -> None:
    out = search(
        mcp,
        cast.alicia,
        tipo="emitida",
        desde="2026-09-01",
        hasta="2026-11-05",
        ambito="nacional",
        estado_cobro="pendiente",
    )
    assert keys_of(out, data) == ["I4"]
    assert out["totales_emitidas"]["n"] == 1 and out["totales_emitidas"]["base_cents"] == 7_000


# --- AC-08 · Límite y totales de todas las coincidencias --------------------------------------------------------------------


def test_the_limit_cuts_the_rows_but_the_totals_cover_every_match(mcp: McpApi, data: Data, cast: Cast) -> None:
    everything = search(mcp, cast.alicia, limite=50)
    cut = search(mcp, cast.alicia, limite=3)
    assert keys_of(cut, data) == ["I5", "I4", "E2"] and cut["truncado"] is True
    assert (
        cut["totales_emitidas"] == everything["totales_emitidas"]
        and cut["totales_gastos"] == everything["totales_gastos"]
    )
    assert search(mcp, cast.alicia, limite=9)["truncado"] is False  # justo todas
    assert search(mcp, cast.alicia, limite=8)["truncado"] is True
    one = search(mcp, cast.alicia, limite=1)
    assert len(one["items"]) == 1 and one["truncado"] is True and one["items"][0]["id"] == data["I5"]


def test_the_default_limit_is_20_and_the_maximum_50_with_more_matches_than_that(
    mcp: McpApi, admin: Connection[DictRow], cast: Cast
) -> None:
    person = cast.beto
    for day in range(55):
        insert(
            admin,
            manual(
                person, date=date(2026, 1, 1 + day % 28), name=f"Gasto de prueba {day:02d}", base=1_000, total=1_000
            ),
        )
    default = search(mcp, person)
    assert len(default["items"]) == 20 and default["truncado"] is True
    biggest = search(mcp, person, limite=50)
    assert len(biggest["items"]) == 50 and biggest["truncado"] is True
    assert (
        biggest["totales_gastos"]["n"] == 55 and biggest["totales_gastos"]["base_cents"] == 55_000
    )  # todas, no solo las 50 devueltas
    assert biggest["totales_emitidas"]["n"] == 0
    assert len({i["id"] for i in biggest["items"]}) == 50


def test_rows_of_the_same_day_come_in_a_stable_order_by_id(mcp: McpApi, admin: Connection[DictRow], cast: Cast) -> None:
    person = cast.beto
    for index in range(6):
        insert(admin, manual(person, date=date(2026, 5, 5), name=f"Mismo día {index}", base=100, total=100))
    first = ids_of(search(mcp, person, limite=50))
    assert first == sorted(first) and first == ids_of(search(mcp, person, limite=50))


# --- AC-09 · Casos límite --------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("arguments", "fragment"),
    [
        ({"desde": "2026-10-01", "hasta": "2026-09-01"}, "«desde»"),
        ({"tipo": "gasto", "ambito": "ue"}, "«ambito» y «estado_cobro»"),
        ({"tipo": "gasto", "estado_cobro": "pendiente"}, "«ambito» y «estado_cobro»"),
        ({"cliente": "   "}, "«cliente»"),
        ({"cliente": ""}, "cliente"),
        ({"cliente": "x" * 101}, "cliente"),
        ({"limite": 0}, "limite"),
        ({"limite": 51}, "limite"),
        ({"limite": "veinte"}, "limite"),
        ({"desde": "31/12/2026"}, "desde"),
        ({"hasta": "mañana"}, "hasta"),
        ({"ambito": "marte"}, "ambito"),
        ({"estado_cobro": "tal vez"}, "estado_cobro"),
        ({"tipo": "todo"}, "tipo"),
    ],
)
def test_incoherent_or_malformed_arguments_are_invalid_params_naming_the_field(
    mcp: McpApi, data: Data, cast: Cast, arguments: dict[str, Any], fragment: str
) -> None:
    code, message = failure(mcp, cast.alicia, **arguments)
    assert code == "invalid_params" and fragment in message
    for echoed in ("31/12/2026", "mañana", "marte", "tal vez", "veinte"):
        assert echoed not in message


def test_a_search_without_matches_is_an_empty_list_with_zero_totals_and_no_error(
    mcp: McpApi, data: Data, cast: Cast
) -> None:
    out = search(mcp, cast.alicia, cliente="nadie se llama así")
    assert out["items"] == [] and out["truncado"] is False
    zero = {"n": 0, "base_cents": 0, "iva_cents": 0, "retencion_cents": 0, "total_cents": 0}
    assert out["totales_emitidas"] == zero and out["totales_gastos"] == zero
    only_invoices = search(mcp, cast.alicia, ambito="ue", desde="2027-01-01")
    assert only_invoices["totales_emitidas"] == zero and only_invoices["totales_gastos"] is None


def test_a_person_without_any_document_gets_empty_results_not_the_ones_of_someone_else(
    mcp: McpApi, data: Data, cast: Cast
) -> None:
    out = search(mcp, cast.beto, limite=50)
    assert out["items"] == [] and out["totales_emitidas"]["n"] == 0 and out["totales_gastos"]["n"] == 0
    response = mcp.call("buscar_facturas", {"cliente": "Estudio"}, mcp.token(cast.beto))
    assert PERCENT not in response.text and "Papelería" not in response.text and data["I1"] not in response.text


# --- Equivalencia con las pantallas y rastro -------------------------------------------------------------------------------------


def test_the_invoices_are_the_ones_of_the_invoices_screen(mcp: McpApi, data: Data, cast: Cast) -> None:
    screen = mcp.web("GET", "/api/invoices?year=2026", cast.alicia).json()
    out = search(mcp, cast.alicia, tipo="emitida", limite=50)
    assert sorted(i["id"] for i in screen) == sorted(ids_of(out))
    by_id = {i["id"]: i for i in out["items"]}
    for invoice in screen:
        found = by_id[invoice["id"]]
        assert (found["base_cents"], found["iva_cents"], found["retencion_cents"], found["total_cents"]) == (
            invoice["base_cents"], invoice["vat_cents"], invoice["irpf_cents"], invoice["total_cents"],
        )  # fmt: skip
        assert found["numero"] == invoice["display_number"] and found["contraparte"] == invoice["client"]["name"]


def test_the_call_is_audited_with_the_filters_but_never_the_client_text(
    mcp: McpApi, data: Data, cast: Cast, audit: Any
) -> None:
    search(mcp, cast.alicia, cliente=QUOTES, ambito="fuera_ue", desde="2026-01-01", limite=5)
    row = audit(cast.alicia)[-1]
    assert row["entity_id"] == "buscar_facturas" and row["metadata"]["ok"] is True
    assert row["metadata"]["params"] == {
        "tipo": "todas",
        "desde": "2026-01-01",
        "ambito": "fuera_ue",
        "limite": 5,
        "tiene_cliente": True,
    }
    assert "Brien" not in json.dumps(row["metadata"])
