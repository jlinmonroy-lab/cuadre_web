"""SQL de `cuadre.mcp`: el rol que figura en la base de datos y la auditoría de lecturas del agente. SQL explícito, con la conexión que da `cuadre.db`."""

import json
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
