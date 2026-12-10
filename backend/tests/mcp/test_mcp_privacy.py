"""SPEC-W-011 hito 5 · Privacidad y forma de las respuestas de las tres herramientas de resumen (D-08, AC-15 y AC-16).

Ninguna respuesta lleva el IBAN de la persona, un domicilio ni el NIF de un tercero: se siembran con marcas únicas (también en las copias congeladas de cada factura) y se buscan
en la respuesta serializada completa. Además, todo importe es un entero, `moneda` es `EUR`, `as_of` es el instante UTC del reloj de la aplicación y cada salida valida contra su modelo.
"""

import json
from datetime import date
from typing import Any

import pytest
from psycopg import Connection
from psycopg.rows import DictRow

from cuadre_contracts.mcp_tools import (
    BorradorTrimestreOutput,
    BuscarFacturasOutput,
    GastosPorCategoriaOutput,
    ResumenPeriodoOutput,
)
from tests.api.test_monthly_api import TODAY
from tests.clocks import FixedClock
from tests.jobs.test_cierre_mensual_job import bill, spend
from tests.mcp.conftest import McpApi, example_output
from tests.rls.invoices_support import ready
from tests.support import Cast, Pool

MARKS = ("MARCAIBAN9917", "MARCADOMICILIO", "NIFCLIENTEMARCA", "DOMCLIENTEMARCA", "NIFPROVEEDORMARCA", "MARCANIFPROPIO")
CALLS: list[tuple[str, dict[str, Any]]] = [
    ("resumen_mes", {"anio": 2026, "mes": 9}),
    ("resumen_mes", {"anio": 2026, "mes": 10}),
    ("resumen_mes", {"anio": 2026, "mes": 11}),
    ("resumen_anio", {"anio": 2026}),
    ("borrador_trimestre", {"anio": 2026, "trimestre": 3}),
    ("borrador_trimestre", {"anio": 2026, "trimestre": 4, "modelo": "303"}),
    ("borrador_trimestre", {"anio": 2026, "trimestre": 3, "modelo": "130"}),
    ("buscar_facturas", {"limite": 50}),
    ("buscar_facturas", {"tipo": "gasto", "limite": 50}),
    ("buscar_facturas", {"cliente": "Cliente", "estado_cobro": "pendiente"}),
    ("gastos_por_categoria", {"anio": 2026}),
    ("gastos_por_categoria", {"anio": 2026, "trimestre": 3}),
]


def no_floats(value: Any, path: str = "") -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            no_floats(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            no_floats(item, f"{path}[{index}]")
    else:
        assert not isinstance(value, float), f"{path} es un float"


def cents_are_integers(value: Any) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if key.endswith("_cents"):
                assert isinstance(item, int) and not isinstance(item, bool), key
            cents_are_integers(item)
    elif isinstance(value, list):
        for item in value:
            cents_are_integers(item)


@pytest.fixture
def sensitive(mcp: McpApi, admin: Connection[DictRow], app_pool: Pool, cast: Cast) -> Cast:
    mcp.use_clock(FixedClock(TODAY))
    person = cast.alicia
    r = ready(
        admin,
        person,
        iban=MARKS[0],
        fiscal_address=f"Calle {MARKS[1]} 5",
        tax_id=MARKS[5],
        legal_name="Alicia Sintética",
    )
    admin.execute(
        "update public.clients set tax_id = %s || upper(substr(md5(id::text), 1, 6)), address = %s || ' ' || substr(id::text, 1, 4) where owner_id = %s",
        (MARKS[2], MARKS[3], person.id),
    )  # antes de facturar: la factura copia al cliente (D-09 de W-007)
    bill(app_pool, admin, person, r, "national", date(2026, 9, 3), 150_000)
    bill(app_pool, admin, person, r, "eu", date(2026, 9, 10), 50_000)
    bill(app_pool, admin, person, r, "non_eu", date(2026, 10, 5), 20_000)
    bill(app_pool, admin, person, r, "national", date(2026, 11, 4), 7_000)
    for day in (date(2026, 9, 5), date(2026, 11, 3)):
        spend(admin, app_pool, person, day, tax_id=f"{MARKS[4]}{day.day}")  # el NIF del proveedor es de un tercero
    return cast


def test_the_marks_really_are_in_the_database(admin: Connection[DictRow], sensitive: Cast) -> None:
    """Sin esto la prueba de abajo no demostraría nada: las marcas están en el perfil, en los clientes, en las facturas y en los gastos."""
    owner = sensitive.alicia.id
    checks = {
        "perfil": "select count(*) as n from public.business_profiles where owner_id = %s and iban = 'MARCAIBAN9917' and fiscal_address like '%%MARCADOMICILIO%%'",
        "clientes": "select count(*) as n from public.clients where owner_id = %s and tax_id like 'NIFCLIENTEMARCA%%' and address like 'DOMCLIENTEMARCA%%'",
        "facturas": "select count(*) as n from public.invoices where owner_id = %s and client_tax_id like 'NIFCLIENTEMARCA%%' and client_address like 'DOMCLIENTEMARCA%%'",
        "gastos": "select count(*) as n from public.expenses where owner_id = %s and supplier_tax_id like 'NIFPROVEEDORMARCA%%'",
    }
    for name, sql in checks.items():
        row = admin.execute(sql, (owner,)).fetchone()
        assert row is not None and row["n"] > 0, name


def test_no_response_carries_an_iban_an_address_or_a_third_party_tax_id(mcp: McpApi, sensitive: Cast) -> None:
    for tool, arguments in CALLS:
        response = mcp.call(tool, arguments, mcp.token(sensitive.alicia))
        assert response.status_code == 200
        assert response.json()["result"]["isError"] is False, (tool, arguments)
        for mark in MARKS:
            assert mark not in response.text, (tool, arguments, mark)
        assert "ES00" not in response.text and "Calle " not in response.text


def test_every_response_has_integer_cents_eur_and_the_clock_instant_and_validates_against_the_contract(
    mcp: McpApi, sensitive: Cast
) -> None:
    models = {
        "buscar_facturas": BuscarFacturasOutput,
        "resumen_mes": ResumenPeriodoOutput,
        "resumen_anio": ResumenPeriodoOutput,
        "borrador_trimestre": BorradorTrimestreOutput,
        "gastos_por_categoria": GastosPorCategoriaOutput,
    }
    for tool, arguments in CALLS:
        result = mcp.call(tool, arguments, mcp.token(sensitive.alicia)).json()["result"]
        output = result["structuredContent"]
        no_floats(output)
        no_floats(json.loads(result["content"][0]["text"]))
        cents_are_integers(output)
        assert output["moneda"] == "EUR" and output["as_of"] == "2026-11-13T08:00:00Z"
        assert models[tool].model_validate(output).model_dump(mode="json") == output


def same_shape(real: Any, example: Any, path: str = "") -> None:
    """Las claves de cada objeto de la salida real son las de su ejemplo del contrato (sin comparar las listas vacías de uno u otro lado)."""
    if isinstance(real, dict) and isinstance(example, dict):
        assert set(real) == set(example), f"{path}: {sorted(set(real) ^ set(example))}"
        for key in real:
            same_shape(real[key], example[key], f"{path}.{key}")
    elif isinstance(real, list) and isinstance(example, list) and real and example:
        same_shape(real[0], example[0], f"{path}[0]")


def test_the_real_output_of_every_tool_has_the_keys_of_its_contract_example(mcp: McpApi, sensitive: Cast) -> None:
    for tool, arguments in CALLS:
        output = mcp.call(tool, arguments, mcp.token(sensitive.alicia)).json()["result"]["structuredContent"]
        same_shape(output, example_output(tool), tool)
