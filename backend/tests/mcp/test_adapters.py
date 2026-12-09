"""SPEC-W-011 hito 5 · Los adaptadores del backend al contrato (D-06 y D-08, AC-15). Puros: reciben los modelos reales del backend y devuelven diccionarios."""

from datetime import UTC, date, datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

import pytest

from cuadre.closing.models import ClientTotalsOut, MonthlyClosing
from cuadre.mcp import adapters
from cuadre.quarters.models import Box130, Box303, Item130, Item303, Modelo130, Modelo303
from cuadre_contracts.mcp_tools import BorradorTrimestreOutput, ResumenPeriodoOutput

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
