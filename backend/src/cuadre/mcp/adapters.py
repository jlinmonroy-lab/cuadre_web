"""Del backend al contrato C3: los mapeos de las tres herramientas de resumen y del borrador trimestral (SPEC-W-011 D-06 y D-08). Código puro.

No calcula ninguna cifra fiscal ni contable (RES-01): recibe lo que ya calcularon `MonthlyClosingService` y `QuarterService` (los mismos modelos que enseñan las
pantallas), lo renombra al vocabulario del contrato y lo devuelve como diccionarios que el servicio valida con el modelo de salida antes de responder. Los modelos
del backend se leen por atributos (sin importarlos) para que este módulo siga sin Pydantic, base de datos ni reloj: `as_of` entra como parámetro.
"""

from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from typing import Any

from cuadre.clients.scope import to_mcp_scope

_STATUS = {"closed": "cerrado", "in_progress": "en_curso", "pending": "en_curso"}
_ITEM_KIND = {"invoice": "emitida", "expense": "gasto"}  # el `quarter` de la casilla 05 del 130 no es un documento
_RESULT_303 = {"a_ingresar": "a_ingresar", "a_compensar": "a_compensar", "a_cero": "cero", "sin_actividad": "cero"}
_RESULT_130 = {"a_ingresar": "a_ingresar", "nada_que_ingresar": "cero", "sin_actividad": "cero"}

DocumentRefs = dict[str, tuple[str | None, str]]  # id -> (número de factura, contraparte)


def _instant(as_of: datetime) -> datetime:
    if as_of.tzinfo is None:
        raise ValueError("`as_of` debe llevar zona horaria")
    return as_of.astimezone(UTC)


# --- resumen_mes y resumen_anio -----------------------------------------------------------------------------------------------------


def has_documents(month: Any) -> bool:
    """Un mes tiene documentos si emitió alguna factura, registró algún gasto con importe o tiene alguna rectificativa (D-09: sin ninguno, `no_data`).

    Una rectificativa no cuenta en `invoice_count` pero mueve el importe del mes y trae su cliente: un mes con solo una rectificativa tiene datos.
    """
    return bool(month.invoice_count > 0 or month.expenses_cents != 0 or month.total_cents != 0 or month.by_client)


def year_has_documents(months: Iterable[Any]) -> bool:
    return any(has_documents(month) for month in months)


def _clients(items: Iterable[Any]) -> list[dict[str, Any]]:
    return [{"cliente": c.name, "ambito": to_mcp_scope(c.scope), "base_cents": c.base_cents} for c in items]


def _income(national: int, eu: int, non_eu: int, total: int) -> dict[str, int]:
    return {"nacional_cents": national, "ue_cents": eu, "fuera_ue_cents": non_eu, "total_cents": total}


def month_summary(month: Any, as_of: datetime) -> dict[str, Any]:
    """El resumen de un mes tal como lo enseña la pantalla Contabilidad mensual: `ytd_cents` es el acumulado del año hasta ese mes."""
    return {
        "anio": month.year,
        "mes": month.month,
        "estado": _STATUS[month.status],
        "ingresos": _income(month.national_cents, month.eu_cents, month.non_eu_cents, month.total_cents),
        "gastos_cents": month.expenses_cents,
        "rendimiento_cents": month.total_cents - month.expenses_cents,
        "por_cliente": _clients(month.by_client),
        "acumulado_anio_cents": month.ytd_cents,
        "n_facturas": month.invoice_count,
        "moneda": "EUR",
        "as_of": _instant(as_of),
    }


def year_summary(year: int, months: Sequence[Any], as_of: datetime) -> dict[str, Any]:
    """El resumen de un año: la suma de los meses que se enseñan (la fila de totales de `GET /api/monthly-closings`).

    `por_cliente` suma los meses por cliente y ámbito, de mayor a menor base y, a igualdad, por nombre; el nombre es el de la última factura que vio ese cliente.
    """
    national = sum(m.national_cents for m in months)
    eu = sum(m.eu_cents for m in months)
    non_eu = sum(m.non_eu_cents for m in months)
    total = sum(m.total_cents for m in months)
    expenses = sum(m.expenses_cents for m in months)
    grouped: dict[tuple[str, str], list[Any]] = {}
    for month in months:  # en orden cronológico: el último nombre gana
        for client in month.by_client:
            entry = grouped.setdefault((client.client_id, client.scope), [client.name, 0])
            entry[0] = client.name
            entry[1] += client.base_cents
    clients = sorted(
        (
            {"cliente": name, "ambito": to_mcp_scope(scope), "base_cents": base}
            for (_, scope), (name, base) in grouped.items()
        ),
        key=lambda c: (-c["base_cents"], c["cliente"]),
    )
    return {
        "anio": year,
        "mes": None,
        "estado": None,
        "ingresos": _income(national, eu, non_eu, total),
        "gastos_cents": expenses,
        "rendimiento_cents": total - expenses,
        "por_cliente": clients,
        "acumulado_anio_cents": total,
        "n_facturas": sum(m.invoice_count for m in months),
        "moneda": "EUR",
        "as_of": _instant(as_of),
    }


# --- borrador_trimestre -------------------------------------------------------------------------------------------------------------


def document_ids(drafts: Iterable[Any]) -> tuple[list[str], list[str]]:
    """Los ids de las facturas y de los gastos que componen las casillas de los borradores, sin repetir y en orden de aparición."""
    invoices: dict[str, None] = {}
    expenses: dict[str, None] = {}
    for draft in drafts:
        for box in draft.boxes:
            for item in box.items:
                if item.kind == "invoice":
                    invoices[str(item.id)] = None
                elif item.kind == "expense":
                    expenses[str(item.id)] = None
    return list(invoices), list(expenses)


def _result(modelo: str, draft: Any) -> tuple[int, str]:
    """El resultado como lo pide el contrato: importe absoluto y tipo. Lo que es «cero» (también un 130 sin nada que ingresar) va con importe 0."""
    table = _RESULT_303 if modelo == "303" else _RESULT_130
    kind = table[draft.result_kind]  # un tipo que no conocemos es un error, no un «cero»
    return (0, kind) if kind == "cero" else (abs(draft.result_cents), kind)


def _box(box: Any, refs: DocumentRefs) -> dict[str, Any]:
    documents = []
    for item in box.items:
        kind = _ITEM_KIND.get(item.kind)
        if kind is None:
            continue
        number, counterparty = refs.get(str(item.id), (None, item.label))
        if kind == "emitida" and number is None:
            number = item.label  # el número que enseña la pantalla
        documents.append({"id": str(item.id), "tipo": kind, "numero": number, "contraparte": counterparty})
    return {"casilla": box.code, "concepto": box.label, "importe_cents": box.amount_cents, "facturas": documents}


def quarter_draft(
    year: int, quarter: int, drafts: Sequence[tuple[str, Any]], refs: DocumentRefs, as_of: datetime
) -> dict[str, Any]:
    """El borrador de uno o dos modelos de un trimestre. `drafts` es `[("303", modelo), ("130", modelo)]` en el orden pedido; no puede estar vacío.

    `plazo_presentacion` y `aviso` son los del primer modelo (el 303 y el 130 vencen el mismo día y llevan el mismo aviso de borrador orientativo).
    """
    if not drafts:
        raise ValueError("Hace falta al menos un modelo")
    models = []
    for modelo, draft in drafts:
        amount, kind = _result(modelo, draft)
        models.append(
            {
                "modelo": modelo,
                "casillas": [_box(box, refs) for box in draft.boxes],
                "resultado_cents": amount,
                "resultado_tipo": kind,
            }
        )
    first = drafts[0][1]
    return {
        "anio": year,
        "trimestre": quarter,
        "plazo_presentacion": first.deadline,
        "orientativo": True,
        "aviso": first.notes[0],
        "modelos": models,
        "moneda": "EUR",
        "as_of": _instant(as_of),
    }
