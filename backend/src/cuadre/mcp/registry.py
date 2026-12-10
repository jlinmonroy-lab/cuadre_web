"""Catálogo de herramientas y registro de lecturas (SPEC-W-011 D-06 y D-15).

`tool_catalog` produce **lo mismo** que `contracts/tools/export_schemas.py::build_tools` para cada herramienta (nombre, título, descripción, esquemas y
anotaciones): una prueba lo compara con `contracts/mcp/v1/tools.json`. No lee ese fichero, que no viaja con la Function (ADR-0016).

Un handler recibe la conexión de la transacción `READ ONLY` ya abierta con la identidad de la persona y el modelo de entrada validado, y devuelve el modelo
de salida (o su diccionario). Una herramienta sin handler responde `internal`: los hitos 5 y 6 añaden las lecturas sin tocar el circuito.
"""

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from cuadre_contracts import TOOLS
from cuadre_contracts.mcp_tools import ToolSpec

if TYPE_CHECKING:  # solo para anotar: este módulo no toca la base de datos (lo vigila la guarda)
    from psycopg import Connection
    from psycopg.rows import DictRow

ToolHandler = Callable[["Connection[DictRow]", Any], BaseModel | Mapping[str, Any]]

_BY_NAME: dict[str, ToolSpec] = {tool.name: tool for tool in TOOLS}
_ANNOTATIONS = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}


def tool_spec(name: str) -> ToolSpec | None:
    return _BY_NAME.get(name)


def tool_catalog() -> list[dict[str, Any]]:
    return [
        {
            "name": tool.name,
            "title": tool.title,
            "description": tool.description,
            "inputSchema": tool.input_model.model_json_schema(mode="validation"),
            "outputSchema": tool.output_model.model_json_schema(mode="serialization"),
            "annotations": dict(_ANNOTATIONS),
        }
        for tool in TOOLS
    ]


# Las lecturas reales se registran aquí en los hitos 5 y 6.
HANDLERS: dict[str, ToolHandler] = {}
