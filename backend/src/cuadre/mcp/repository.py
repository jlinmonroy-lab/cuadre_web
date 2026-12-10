"""SQL de `cuadre.mcp`: el rol que figura en la base de datos y la auditoría de lecturas del agente. SQL explícito, con la conexión que da `cuadre.db`."""

import json
from datetime import date
from typing import Any
from uuid import UUID

from psycopg import Connection
from psycopg.rows import DictRow

from cuadre.invoicing.numbering import display_number


def current_role(conn: Connection[DictRow]) -> str | None:
    """El rol de la persona según `profiles.role`, o `None` si la cuenta está suspendida o no tiene perfil (`private.app_role()`)."""
    row = conn.execute("SELECT private.app_role()::text AS role").fetchone()
    return None if row is None else row["role"]


def log_agent_read(
    conn: Connection[DictRow],
    tool: str,
    params: dict[str, Any],
    conversation: UUID,
    duration_ms: int,
    ok: bool,  # noqa: FBT001 - es un dato de la fila, no un modo
) -> None:
    """Anota que el agente leyó datos (D-10). Nunca recibe lo leído: la función de la base de datos rechaza lo que no sea de su lista cerrada."""
    conn.execute(
        "SELECT app.log_agent_read(%s, %s::jsonb, %s, %s, %s)",
        (tool, json.dumps(params), conversation, duration_ms, ok),
    )


INVOICE_REFS_SQL = """
SELECT id, series_code, number, client_name
  FROM public.invoices
 WHERE owner_id = (SELECT private.read_owner()) AND id = ANY(%(ids)s::uuid[])
"""

EXPENSE_REFS_SQL = """
SELECT id, invoice_number, supplier_name
  FROM public.expenses
 WHERE owner_id = (SELECT private.read_owner()) AND id = ANY(%(ids)s::uuid[])
"""


def document_refs(
    conn: Connection[DictRow], invoice_ids: list[str], expense_ids: list[str]
) -> dict[str, tuple[str | None, str]]:
    """Para cada documento de las casillas de un borrador, su `(número, contraparte)`: el número de la factura emitida y el nombre del cliente, o el número
    de la factura del proveedor (puede no haberlo) y el proveedor. Una consulta por tipo. Nunca el NIF, el domicilio ni el IBAN de nadie (D-08)."""
    refs: dict[str, tuple[str | None, str]] = {}
    if invoice_ids:
        for row in conn.execute(INVOICE_REFS_SQL, {"ids": invoice_ids}).fetchall():
            refs[str(row["id"])] = (display_number(row["series_code"], row["number"]), row["client_name"])
    if expense_ids:
        for row in conn.execute(EXPENSE_REFS_SQL, {"ids": expense_ids}).fetchall():
            refs[str(row["id"])] = (row["invoice_number"], row["supplier_name"])
    return refs


# --- buscar_facturas (SPEC-W-011 D-07 a D-09) ----------------------------------------------------------------------------------------
#
# Una CTE une las facturas emitidas (también las rectificativas, con sus importes negativos) y los gastos no anulados con las mismas columnas. El texto de `cliente`
# se busca con `strpos(lower(...), lower(...))`, nunca con `LIKE`: `%`, `_`, comillas y barras valen lo que son. `ambito` y `estado_cobro` solo pueden coincidir con
# facturas ordinarias. Las filas se cortan a `limite + 1` (una de más avisa de `truncado`); los totales se calculan en la base sobre TODAS las coincidencias.

HITS_SQL = """
WITH hits AS (
  SELECT 'emitida'::text AS tipo, i.id, i.issue_date AS fecha, i.series_code, i.number, NULL::text AS numero_proveedor,
         i.client_name AS contraparte, i.client_scope::text AS ambito,
         i.base_cents, i.vat_cents, i.irpf_cents AS retencion_cents, i.total_cents,
         CASE WHEN i.kind = 'standard' THEN i.paid_at IS NOT NULL END AS cobrada
    FROM public.invoices i
   WHERE i.owner_id = (SELECT private.read_owner()) AND %(want_invoices)s::boolean
     AND (%(desde)s::date IS NULL OR i.issue_date >= %(desde)s::date)
     AND (%(hasta)s::date IS NULL OR i.issue_date <= %(hasta)s::date)
     AND (%(cliente)s::text IS NULL OR strpos(lower(i.client_name), lower(%(cliente)s::text)) > 0)
     AND (%(ambito)s::text IS NULL OR (i.kind = 'standard' AND i.client_scope::text = %(ambito)s::text))
     AND (%(cobro)s::boolean IS NULL OR (i.kind = 'standard' AND (i.paid_at IS NOT NULL) = %(cobro)s::boolean))
  UNION ALL
  SELECT 'gasto', e.id, e.expense_date, NULL, NULL, e.invoice_number, e.supplier_name, NULL,
         e.base_cents, e.vat_cents, e.withholding_cents, e.total_cents, NULL
    FROM public.expenses e
   WHERE e.owner_id = (SELECT private.read_owner()) AND e.voided_at IS NULL AND %(want_expenses)s::boolean
     AND (%(desde)s::date IS NULL OR e.expense_date >= %(desde)s::date)
     AND (%(hasta)s::date IS NULL OR e.expense_date <= %(hasta)s::date)
     AND (%(cliente)s::text IS NULL OR strpos(lower(e.supplier_name), lower(%(cliente)s::text)) > 0)
)
"""

ROWS_SQL = HITS_SQL + "SELECT * FROM hits ORDER BY fecha DESC, id LIMIT %(limit)s"
TOTALS_SQL = (
    HITS_SQL
    + """
SELECT tipo, count(*)::int AS n, sum(base_cents)::bigint AS base_cents, sum(vat_cents)::bigint AS vat_cents,
       sum(retencion_cents)::bigint AS retencion_cents, sum(total_cents)::bigint AS total_cents
  FROM hits GROUP BY tipo
"""
)


def search_documents(conn: Connection[DictRow], filters: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    """Hasta `limit` coincidencias, por fecha descendente y luego por id, con el número ya formateado: la más reciente primero. Pide `limit + 1` a quien llama."""
    rows = conn.execute(ROWS_SQL, {**filters, "limit": limit}).fetchall()
    for row in rows:
        row["numero"] = (
            display_number(row["series_code"], row["number"]) if row["tipo"] == "emitida" else row["numero_proveedor"]
        )
    return [dict(row) for row in rows]


def search_totals(conn: Connection[DictRow], filters: dict[str, Any]) -> dict[str, dict[str, int]]:
    """Los totales de TODAS las coincidencias por clase (`emitida` y `gasto`); una clase sin coincidencias no aparece."""
    return {
        row["tipo"]: {k: int(row[k]) for k in ("n", "base_cents", "vat_cents", "retencion_cents", "total_cents")}
        for row in conn.execute(TOTALS_SQL, filters).fetchall()
    }


# --- gastos_por_categoria ------------------------------------------------------------------------------------------------------------

BY_CATEGORY_SQL = """
SELECT category::text AS category, count(*)::int AS n, sum(base_cents)::bigint AS base_cents, sum(vat_cents)::bigint AS vat_cents,
       sum(withholding_cents)::bigint AS withholding_cents, sum(total_cents)::bigint AS total_cents
  FROM public.expenses
 WHERE owner_id = (SELECT private.read_owner()) AND voided_at IS NULL AND expense_date >= %(start)s AND expense_date < %(end)s
 GROUP BY category
"""


def expenses_by_category(conn: Connection[DictRow], start: date, end: date) -> list[dict[str, Any]]:
    """Los gastos no anulados con fecha en `[start, end)` agrupados por categoría. La suma la hace la base de datos: no hay tope de filas que cortar."""
    return [dict(row) for row in conn.execute(BY_CATEGORY_SQL, {"start": start, "end": end}).fetchall()]
