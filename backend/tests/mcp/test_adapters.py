"""SPEC-W-011 hito 5 · Los adaptadores del backend al contrato (D-06 y D-08, AC-15). Puros: reciben los modelos reales del backend y devuelven diccionarios."""

from datetime import UTC, date, datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

import pytest

from cuadre.closing.models import ClientTotalsOut, MonthlyClosing
from cuadre.mcp import adapters
from cuadre.quarters.models import Box130, Box303, Item130, Item303, Modelo130, Modelo303
from cuadre.validators.categories import LABELS, ExpenseCategory
from cuadre_contracts.mcp_tools import (
    BorradorTrimestreOutput,
    BuscarFacturasOutput,
    GastosPorCategoriaOutput,
    ResumenPeriodoOutput,
)

AS_OF = datetime(2026, 11, 13, 8, 0, tzinfo=UTC)
INVOICE = "11111111-1111-4111-8111-111111111111"
EXPENSE = "22222222-2222-4222-8222-222222222222"
OTHER = "33333333-3333-4333-8333-333333333333"


def month(**over: Any) -> MonthlyClosing:
    values: dict[str, Any] = {
        "year": 2026, "month": 9, "status": "closed", "invoice_count": 2, "national_cents": 150_000, "eu_cents": 50_000,
        "non_eu_cents": 0, "total_cents": 200_000, "expenses_cents": 10_000, "result_cents": 190_000, "ytd_cents": 200_000,
        "revision": 1, "closed_at": AS_OF,
        "by_client": [
            ClientTotalsOut(client_id="c1", name="Estudio Norte S.L.", scope="national", base_cents=150_000, invoice_count=1),
            ClientTotalsOut(client_id="c2", name="Kreativ GmbH", scope="eu", base_cents=50_000, invoice_count=1),
        ],
    }  # fmt: skip
    return MonthlyClosing(**{**values, **over})


def no_floats(value: Any) -> None:
    if isinstance(value, dict):
        for item in value.values():
            no_floats(item)
    elif isinstance(value, list):
        for item in value:
            no_floats(item)
    else:
        assert not isinstance(value, float), value


# --- resumen_mes -------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "expected"), [("closed", "cerrado"), ("in_progress", "en_curso"), ("pending", "en_curso")]
)
def test_the_month_status_is_mapped_to_the_contract(status: str, expected: str) -> None:
    assert adapters.month_summary(month(status=status), AS_OF)["estado"] == expected


def test_a_month_summary_has_the_figures_of_the_screen_and_validates_against_the_contract() -> None:
    summary = adapters.month_summary(month(), AS_OF)
    assert summary["ingresos"] == {
        "nacional_cents": 150_000,
        "ue_cents": 50_000,
        "fuera_ue_cents": 0,
        "total_cents": 200_000,
    }
    assert (summary["gastos_cents"], summary["rendimiento_cents"]) == (10_000, 190_000)
    assert (summary["acumulado_anio_cents"], summary["n_facturas"], summary["anio"], summary["mes"]) == (
        200_000,
        2,
        2026,
        9,
    )
    assert summary["por_cliente"] == [
        {"cliente": "Estudio Norte S.L.", "ambito": "nacional", "base_cents": 150_000},
        {"cliente": "Kreativ GmbH", "ambito": "ue", "base_cents": 50_000},
    ]
    assert summary["moneda"] == "EUR"
    validated = ResumenPeriodoOutput.model_validate(summary)
    no_floats(validated.model_dump(mode="json"))


def test_a_loss_keeps_its_sign_in_the_result_and_the_ytd_is_the_one_of_the_screen() -> None:
    summary = adapters.month_summary(
        month(
            total_cents=7_000,
            non_eu_cents=7_000,
            national_cents=0,
            eu_cents=0,
            expenses_cents=10_000,
            ytd_cents=227_000,
            by_client=[],
        ),
        AS_OF,
    )
    assert (
        summary["rendimiento_cents"] == -3_000
        and summary["acumulado_anio_cents"] == 227_000
        and summary["por_cliente"] == []
    )


def test_the_scope_names_are_the_ones_of_the_contract() -> None:
    clients = [
        ClientTotalsOut(client_id=str(i), name=f"C{i}", scope=s, base_cents=1, invoice_count=1)
        for i, s in enumerate(("national", "eu", "non_eu"))
    ]
    assert [c["ambito"] for c in adapters.month_summary(month(by_client=clients), AS_OF)["por_cliente"]] == [
        "nacional",
        "ue",
        "fuera_ue",
    ]


def test_as_of_is_always_utc_and_needs_a_time_zone() -> None:
    madrid = datetime(2026, 11, 13, 9, 30, tzinfo=timezone(timedelta(hours=1)))
    assert adapters.month_summary(month(), madrid)["as_of"] == datetime(2026, 11, 13, 8, 30, tzinfo=UTC)
    assert adapters.month_summary(month(), madrid)["as_of"].utcoffset() == timedelta(0)
    with pytest.raises(ValueError, match="zona horaria"):
        adapters.month_summary(month(), datetime(2026, 11, 13, 8, 0))  # noqa: DTZ001


def figures(invoices: int = 0, expenses: int = 0, total: int = 0, clients: int = 0) -> SimpleNamespace:
    return SimpleNamespace(
        invoice_count=invoices, expenses_cents=expenses, total_cents=total, by_client=[object()] * clients
    )


@pytest.mark.parametrize(
    ("month_figures", "expected"),
    [
        (figures(), False),
        (figures(invoices=1), True),
        (figures(expenses=100), True),
        (figures(expenses=-100), True),
        (figures(invoices=2, expenses=5), True),
        (
            figures(total=-40_000, clients=1),
            True,
        ),  # solo una rectificativa: no cuenta como factura, pero el mes tiene datos
        (figures(total=-40_000), True),
        (figures(clients=1), True),
    ],
)
def test_a_month_has_documents_if_it_billed_spent_or_was_rectified(
    month_figures: SimpleNamespace, expected: bool
) -> None:
    assert adapters.has_documents(month_figures) is expected


def test_a_year_has_documents_if_any_month_has() -> None:
    empty = figures()
    full = figures(invoices=1)
    assert not adapters.year_has_documents([]) and not adapters.year_has_documents([empty, empty])
    assert adapters.year_has_documents([empty, full])


# --- resumen_anio ------------------------------------------------------------------------------------------------------------------


def test_a_year_summary_adds_the_months_and_groups_the_clients_by_client_and_scope() -> None:
    sep = month()
    oct_ = month(
        month=10, status="pending", invoice_count=1, national_cents=20_000, eu_cents=0, total_cents=20_000, expenses_cents=0, ytd_cents=220_000,
        by_client=[ClientTotalsOut(client_id="c1", name="Estudio Norte, S.L.", scope="national", base_cents=20_000, invoice_count=1)],
    )  # fmt: skip
    summary = adapters.year_summary(2026, [sep, oct_], AS_OF)
    assert (summary["anio"], summary["mes"], summary["estado"]) == (2026, None, None)
    assert summary["ingresos"] == {
        "nacional_cents": 170_000,
        "ue_cents": 50_000,
        "fuera_ue_cents": 0,
        "total_cents": 220_000,
    }
    assert (
        summary["gastos_cents"],
        summary["rendimiento_cents"],
        summary["acumulado_anio_cents"],
        summary["n_facturas"],
    ) == (10_000, 210_000, 220_000, 3)
    assert summary["por_cliente"] == [
        {
            "cliente": "Estudio Norte, S.L.",
            "ambito": "nacional",
            "base_cents": 170_000,
        },  # el nombre de la última factura
        {"cliente": "Kreativ GmbH", "ambito": "ue", "base_cents": 50_000},
    ]
    ResumenPeriodoOutput.model_validate(summary)


def test_the_same_client_in_two_scopes_stays_separate_and_the_order_is_by_amount_then_name() -> None:
    clients = [
        ClientTotalsOut(client_id="c1", name="Beta", scope="national", base_cents=100, invoice_count=1),
        ClientTotalsOut(client_id="c1", name="Beta", scope="eu", base_cents=300, invoice_count=1),
        ClientTotalsOut(client_id="c2", name="Alfa", scope="national", base_cents=100, invoice_count=1),
    ]
    summary = adapters.year_summary(2026, [month(by_client=clients)], AS_OF)
    assert [(c["cliente"], c["ambito"], c["base_cents"]) for c in summary["por_cliente"]] == [
        ("Beta", "ue", 300), ("Alfa", "nacional", 100), ("Beta", "nacional", 100),
    ]  # fmt: skip


# --- borrador_trimestre ------------------------------------------------------------------------------------------------------------


def item303(kind: str, ident: str, label: str) -> Item303:
    return Item303(kind=kind, id=ident, label=label, date=date(2026, 2, 1), base_cents=1_000, vat_cents=210)  # type: ignore[arg-type]


def draft303(kind: str = "a_ingresar", result: int = 5_000, **over: Any) -> Modelo303:
    boxes = [
        Box303(code="01", label="Base", group="devengado", measure="base", amount_cents=1_000, items=[item303("invoice", INVOICE, "2026-001")], components=[]),
        Box303(code="28", label="Base deducible", group="deducible", measure="base", amount_cents=1_000, items=[item303("expense", EXPENSE, "Papelería Sol")], components=[]),
        Box303(code="46", label="Resultado", group="resultado", measure=None, amount_cents=result, items=[], components=["27", "45"]),
    ]  # fmt: skip
    values: dict[str, Any] = {
        "year": 2026, "quarter": 1, "period_start": date(2026, 1, 1), "period_end": date(2026, 4, 1), "deadline": date(2026, 4, 20),
        "deadline_status": "plazo_cerrado", "boxes": boxes, "result_cents": result, "result_kind": kind,
        "notes": ["Borrador orientativo calculado con tus registros.", "No incluye compensaciones."],
    }  # fmt: skip
    return Modelo303(**{**values, **over})


def draft130(kind: str = "a_ingresar", result: int = 3_000) -> Modelo130:
    boxes = [
        Box130(
            code="05", label="Pagos anteriores", group="pagos", amount_cents=500,
            items=[
                Item130(kind="quarter", id="T1", label="T1 de 2026", date=date(2026, 3, 31), amount_cents=500),
                Item130(kind="invoice", id=INVOICE, label="2026-001", date=date(2026, 5, 2), amount_cents=0),
            ],
            components=[],
        ),
        Box130(code="07", label="Resultado", group="resultado", amount_cents=result, items=[], components=["04"]),
    ]  # fmt: skip
    return Modelo130(
        year=2026, quarter=2, period_start=date(2026, 1, 1), period_end=date(2026, 7, 1), deadline=date(2026, 7, 20), deadline_status="plazo_abierto",
        boxes=boxes, result_cents=result, result_kind=kind, withheld_share_percent=None, notes=["Borrador orientativo del 130.", "x"],
    )  # fmt: skip


REFS = {INVOICE: ("2026-001", "Estudio Norte S.L."), EXPENSE: ("F-77", "Papelería Sol")}


@pytest.mark.parametrize(
    ("kind", "result", "expected"),
    [
        ("a_ingresar", 5_000, (5_000, "a_ingresar")),
        ("a_compensar", -2_500, (2_500, "a_compensar")),
        ("a_cero", 0, (0, "cero")),
        ("sin_actividad", 0, (0, "cero")),
    ],
)
def test_the_303_result_is_absolute_and_zero_kinds_are_cero(kind: str, result: int, expected: tuple[int, str]) -> None:
    out = adapters.quarter_draft(2026, 1, [("303", draft303(kind, result))], REFS, AS_OF)
    (model,) = out["modelos"]
    assert (model["resultado_cents"], model["resultado_tipo"]) == expected


@pytest.mark.parametrize(
    ("kind", "result", "expected"),
    [
        ("a_ingresar", 3_000, (3_000, "a_ingresar")),
        ("nada_que_ingresar", -800, (0, "cero")),
        ("nada_que_ingresar", 0, (0, "cero")),
        ("sin_actividad", 0, (0, "cero")),
    ],
)
def test_the_130_result_never_shows_a_positive_amount_with_the_kind_cero(
    kind: str, result: int, expected: tuple[int, str]
) -> None:
    out = adapters.quarter_draft(2026, 2, [("130", draft130(kind, result))], REFS, AS_OF)
    assert (out["modelos"][0]["resultado_cents"], out["modelos"][0]["resultado_tipo"]) == expected


def test_an_unknown_result_kind_is_an_error_not_a_cero() -> None:
    unknown = SimpleNamespace(
        result_kind="inventado", result_cents=100, boxes=[], deadline=date(2026, 4, 20), notes=["x"]
    )
    with pytest.raises(KeyError):
        adapters.quarter_draft(2026, 1, [("303", unknown)], REFS, AS_OF)


def test_the_boxes_keep_their_code_label_and_amount_and_list_their_documents_with_number_and_counterparty() -> None:
    out = adapters.quarter_draft(2026, 1, [("303", draft303())], REFS, AS_OF)
    boxes = {b["casilla"]: b for b in out["modelos"][0]["casillas"]}
    assert [b["casilla"] for b in out["modelos"][0]["casillas"]] == ["01", "28", "46"]
    assert (boxes["01"]["concepto"], boxes["01"]["importe_cents"]) == ("Base", 1_000)
    assert boxes["01"]["facturas"] == [
        {"id": INVOICE, "tipo": "emitida", "numero": "2026-001", "contraparte": "Estudio Norte S.L."}
    ]
    assert boxes["28"]["facturas"] == [
        {"id": EXPENSE, "tipo": "gasto", "numero": "F-77", "contraparte": "Papelería Sol"}
    ]
    assert boxes["46"]["facturas"] == []  # los totales no llevan documentos


def test_without_a_reference_the_document_keeps_what_the_screen_shows() -> None:
    out = adapters.quarter_draft(2026, 1, [("303", draft303())], {}, AS_OF)
    boxes = {b["casilla"]: b for b in out["modelos"][0]["casillas"]}
    assert (
        boxes["01"]["facturas"][0]["numero"] == "2026-001" and boxes["01"]["facturas"][0]["contraparte"] == "2026-001"
    )
    assert boxes["28"]["facturas"][0]["numero"] is None and boxes["28"]["facturas"][0]["contraparte"] == "Papelería Sol"


def test_a_previous_quarter_of_the_130_is_not_a_document() -> None:
    out = adapters.quarter_draft(2026, 2, [("130", draft130())], REFS, AS_OF)
    (box05,) = [b for b in out["modelos"][0]["casillas"] if b["casilla"] == "05"]
    assert [f["tipo"] for f in box05["facturas"]] == ["emitida"] and box05["importe_cents"] == 500


def test_the_deadline_and_the_notice_are_the_ones_of_the_first_model_and_it_is_always_orientative() -> None:
    out = adapters.quarter_draft(2026, 1, [("303", draft303()), ("130", draft130())], REFS, AS_OF)
    assert [m["modelo"] for m in out["modelos"]] == ["303", "130"]
    assert (
        out["plazo_presentacion"] == date(2026, 4, 20)
        and out["aviso"] == "Borrador orientativo calculado con tus registros."
    )
    assert out["orientativo"] is True and (out["anio"], out["trimestre"], out["moneda"]) == (2026, 1, "EUR")
    validated = BorradorTrimestreOutput.model_validate(out)
    no_floats(validated.model_dump(mode="json"))


def test_a_draft_needs_at_least_one_model() -> None:
    with pytest.raises(ValueError, match="al menos un modelo"):
        adapters.quarter_draft(2026, 1, [], REFS, AS_OF)


def test_the_document_ids_are_listed_once_by_kind_and_a_previous_quarter_is_not_one() -> None:
    both = [draft303(), draft130()]
    assert adapters.document_ids(both) == ([INVOICE], [EXPENSE])
    other = draft303()
    other.boxes[0].items.append(item303("invoice", OTHER, "2026-002"))
    assert adapters.document_ids([other, draft303()]) == ([INVOICE, OTHER], [EXPENSE])


# --- buscar_facturas ---------------------------------------------------------------------------------------------------------------


def params(**over: Any) -> SimpleNamespace:
    values: dict[str, Any] = {
        "tipo": "todas",
        "desde": None,
        "hasta": None,
        "cliente": None,
        "ambito": None,
        "estado_cobro": None,
        "limite": 20,
    }
    return SimpleNamespace(**{**values, **over})


def test_the_default_filters_search_everything() -> None:
    assert adapters.search_filters(params()) == {
        "desde": None, "hasta": None, "cliente": None, "ambito": None, "cobro": None, "want_invoices": True, "want_expenses": True,
    }  # fmt: skip


@pytest.mark.parametrize(
    ("over", "expected"),
    [
        ({"tipo": "emitida"}, {"want_invoices": True, "want_expenses": False}),
        ({"tipo": "gasto"}, {"want_invoices": False, "want_expenses": True}),
        ({"ambito": "ue"}, {"want_invoices": True, "want_expenses": False, "ambito": "eu"}),
        ({"ambito": "nacional"}, {"ambito": "national", "want_expenses": False}),
        ({"ambito": "fuera_ue"}, {"ambito": "non_eu", "want_expenses": False}),
        ({"estado_cobro": "cobrada"}, {"cobro": True, "want_expenses": False}),
        ({"estado_cobro": "pendiente"}, {"cobro": False, "want_expenses": False}),
        (
            {"tipo": "emitida", "estado_cobro": "pendiente"},
            {"cobro": False, "want_invoices": True, "want_expenses": False},
        ),
    ],
)
def test_scope_and_payment_state_leave_the_expenses_out_and_use_the_database_vocabulary(
    over: dict[str, Any], expected: dict[str, Any]
) -> None:
    filters = adapters.search_filters(params(**over))
    assert {key: filters[key] for key in expected} == expected


def test_the_client_text_is_trimmed() -> None:
    assert adapters.search_filters(params(cliente="  Estudio %  "))["cliente"] == "Estudio %"


@pytest.mark.parametrize(
    ("over", "fragment"),
    [
        ({"desde": date(2026, 10, 1), "hasta": date(2026, 9, 1)}, "«desde»"),
        ({"tipo": "gasto", "ambito": "ue"}, "«ambito» y «estado_cobro»"),
        ({"tipo": "gasto", "estado_cobro": "cobrada"}, "«ambito» y «estado_cobro»"),
        ({"cliente": "   "}, "«cliente»"),
    ],
)
def test_an_incoherent_filter_is_a_filter_error_that_does_not_echo_values(over: dict[str, Any], fragment: str) -> None:
    with pytest.raises(adapters.FilterError) as caught:
        adapters.search_filters(params(**over))
    assert fragment in str(caught.value) and "2026" not in str(caught.value)


def hit(kind: str, ident: str, **over: Any) -> dict[str, Any]:
    emitted = kind == "emitida"
    values: dict[str, Any] = {
        "tipo": kind, "id": ident, "fecha": date(2026, 9, 3), "numero": "2026-001" if emitted else "F-77",
        "contraparte": "Estudio Norte" if emitted else "Papelería Sol", "ambito": "national" if emitted else None,
        "base_cents": 1_000, "vat_cents": 210, "retencion_cents": 150 if emitted else 0, "total_cents": 1_060 if emitted else 1_210,
        "cobrada": True if emitted else None,
    }  # fmt: skip
    return {**values, **over}


def test_the_search_result_maps_each_document_to_the_contract_and_marks_the_truncation() -> None:
    rows = [hit("emitida", INVOICE), hit("gasto", EXPENSE), hit("emitida", OTHER, cobrada=None, base_cents=-500)]
    filters = adapters.search_filters(params())
    totals = {
        "emitida": {"n": 5, "base_cents": 9, "vat_cents": 8, "retencion_cents": 7, "total_cents": 10},
        "gasto": {"n": 1, "base_cents": 1_000, "vat_cents": 210, "retencion_cents": 0, "total_cents": 1_210},
    }
    out = adapters.search_result(rows, totals, 2, filters, AS_OF)
    assert out["truncado"] is True and [i["id"] for i in out["items"]] == [
        INVOICE,
        EXPENSE,
    ]  # la fila de más solo avisa
    emitted, spent = out["items"]
    assert (emitted["tipo"], emitted["ambito"], emitted["cobrada"], emitted["numero"], emitted["iva_cents"]) == (
        "emitida",
        "nacional",
        True,
        "2026-001",
        210,
    )
    assert (spent["tipo"], spent["ambito"], spent["cobrada"], spent["numero"], spent["retencion_cents"]) == (
        "gasto",
        None,
        None,
        "F-77",
        0,
    )
    assert out["totales_emitidas"] == {
        "n": 5,
        "base_cents": 9,
        "iva_cents": 8,
        "retencion_cents": 7,
        "total_cents": 10,
    }  # los de todas, no los de las filas
    assert adapters.search_result(rows, totals, 3, filters, AS_OF)["truncado"] is False
    validated = BuscarFacturasOutput.model_validate(out)
    no_floats(validated.model_dump(mode="json"))


def test_the_excluded_class_has_null_totals_and_the_included_one_without_matches_has_zeros() -> None:
    zero = {"n": 0, "base_cents": 0, "iva_cents": 0, "retencion_cents": 0, "total_cents": 0}
    only_invoices = adapters.search_result([], {}, 20, adapters.search_filters(params(ambito="ue")), AS_OF)
    assert (
        only_invoices["totales_emitidas"] == zero
        and only_invoices["totales_gastos"] is None
        and only_invoices["items"] == []
    )
    only_expenses = adapters.search_result([], {}, 20, adapters.search_filters(params(tipo="gasto")), AS_OF)
    assert only_expenses["totales_emitidas"] is None and only_expenses["totales_gastos"] == zero
    both = adapters.search_result([], {}, 20, adapters.search_filters(params()), AS_OF)
    assert both["totales_emitidas"] == zero and both["totales_gastos"] == zero and both["truncado"] is False


# --- gastos_por_categoria ----------------------------------------------------------------------------------------------------------


TODAY = date(2026, 11, 13)


@pytest.mark.parametrize(
    ("year", "month", "quarter", "expected"),
    [
        (2026, None, None, (date(2026, 1, 1), date(2027, 1, 1))),
        (2025, None, None, (date(2025, 1, 1), date(2026, 1, 1))),
        (2026, 2, None, (date(2026, 2, 1), date(2026, 3, 1))),
        (2025, 12, None, (date(2025, 12, 1), date(2026, 1, 1))),
        (2026, 11, None, (date(2026, 11, 1), date(2026, 12, 1))),
        (2026, None, 1, (date(2026, 1, 1), date(2026, 4, 1))),
        (2026, None, 3, (date(2026, 7, 1), date(2026, 10, 1))),
        (2026, None, 4, (date(2026, 10, 1), date(2027, 1, 1))),
        (2025, None, 4, (date(2025, 10, 1), date(2026, 1, 1))),
    ],
)
def test_the_period_is_the_year_the_month_or_the_quarter(
    year: int, month: int | None, quarter: int | None, expected: tuple[date, date]
) -> None:
    assert adapters.period_bounds(year, month, quarter, TODAY) == expected


@pytest.mark.parametrize(("year", "month", "quarter"), [(2026, 12, None), (2027, None, None), (2027, 1, None)])
def test_a_period_that_has_not_started_is_an_error(year: int, month: int | None, quarter: int | None) -> None:
    with pytest.raises(adapters.PeriodError, match="todavía no ha empezado"):
        adapters.period_bounds(year, month, quarter, TODAY)


def test_the_current_quarter_and_month_are_valid() -> None:
    assert adapters.period_bounds(2026, None, 4, TODAY)[0] == date(2026, 10, 1)
    assert adapters.period_bounds(2026, 11, None, TODAY)[0] == date(2026, 11, 1)
    assert adapters.period_bounds(2026, None, None, TODAY)[0] == date(2026, 1, 1)


def test_a_month_and_a_quarter_together_are_an_error() -> None:
    with pytest.raises(adapters.PeriodError, match="«mes» o «trimestre»"):
        adapters.period_bounds(2026, 3, 1, TODAY)


def category_rows() -> list[dict[str, Any]]:
    return [
        {
            "category": "supplies",
            "n": 1,
            "base_cents": 3_000,
            "vat_cents": 630,
            "withholding_cents": 0,
            "total_cents": 3_630,
        },
        {
            "category": "software",
            "n": 3,
            "base_cents": 25_000,
            "vat_cents": 5_250,
            "withholding_cents": 0,
            "total_cents": 30_250,
        },
        {
            "category": "advisory",
            "n": 1,
            "base_cents": 20_000,
            "vat_cents": 4_200,
            "withholding_cents": 3_000,
            "total_cents": 21_200,
        },
    ]


def test_the_category_summary_has_spanish_names_is_ordered_by_total_and_adds_up() -> None:
    out = adapters.category_summary(2026, None, 4, category_rows(), AS_OF)
    assert [c["categoria"] for c in out["categorias"]] == [
        LABELS[ExpenseCategory.software],
        LABELS[ExpenseCategory.advisory],
        LABELS[ExpenseCategory.supplies],
    ]
    assert [c["total_cents"] for c in out["categorias"]] == [30_250, 21_200, 3_630]
    assert out["total"] == {
        "n": 5,
        "base_cents": 48_000,
        "iva_cents": 10_080,
        "retencion_cents": 3_000,
        "total_cents": 55_080,
    }
    assert (out["anio"], out["mes"], out["trimestre"], out["moneda"]) == (2026, None, 4, "EUR")
    validated = GastosPorCategoriaOutput.model_validate(out)
    no_floats(validated.model_dump(mode="json"))


def test_equal_totals_are_ordered_by_name_and_an_unknown_category_is_an_error() -> None:
    rows = [
        {"category": "supplies", "n": 1, "base_cents": 1, "vat_cents": 0, "withholding_cents": 0, "total_cents": 100},
        {"category": "software", "n": 1, "base_cents": 1, "vat_cents": 0, "withholding_cents": 0, "total_cents": 100},
    ]
    names = [c["categoria"] for c in adapters.category_summary(2026, None, None, rows, AS_OF)["categorias"]]
    assert names == sorted(names)
    with pytest.raises(ValueError):
        adapters.category_summary(2026, None, None, [{**rows[0], "category": "inventada"}], AS_OF)
