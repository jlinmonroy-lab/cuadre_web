"""SQL de `cuadre.mcp`: el rol que figura en la base de datos y la auditoría de lecturas del agente. SQL explícito, con la conexión que da `cuadre.db`."""

import json
from typing import Any
from uuid import UUID

from psycopg import Connection
from psycopg.rows import DictRow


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
