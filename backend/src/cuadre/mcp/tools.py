"""Las lecturas de las herramientas MCP (SPEC-W-011 D-06 a D-09). Aquí solo se orquesta: cada handler llama a las variantes `*_on(conn, …)` de los servicios que ya
calculan lo que enseñan las pantallas, con la conexión de la transacción `READ ONLY` que abrió el servidor, y adapta el resultado al contrato con `adapters.py`.

Sin duplicar ninguna regla fiscal ni contable (RES-01). Los errores de esos servicios (`ProblemError` de la API) se traducen a los errores de herramienta del contrato
con un texto en español que no repite lo recibido ni datos de la persona.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from cuadre.closing.service import MonthlyClosingService
from cuadre.core.clock import Clock, today_in_madrid
from cuadre.core.errors import ProblemError
from cuadre.mcp import adapters, repository
from cuadre.mcp.errors import ToolFailure
from cuadre.mcp.registry import ToolHandler
from cuadre.quarters.service import QuarterService

if TYPE_CHECKING:
    from psycopg import Connection
    from psycopg.rows import DictRow
    from psycopg_pool import ConnectionPool

INVALID_PERIOD = "El periodo no es válido: el año va de 2000 a 2100, el mes de 1 a 12 y el trimestre de 1 a 4."
FUTURE_PERIOD = "Ese periodo todavía no ha empezado."
TOO_LARGE = "Ese trimestre tiene demasiados documentos para generar su borrador por aquí. Consúltalo en la pantalla de Trimestres."
NO_DATA_MONTH = "No hay facturas ni gastos en ese mes."
NO_DATA_YEAR = "No hay facturas ni gastos en ese año."
NO_EXPENSES = "No hay gastos registrados en ese periodo."
NOT_ACTIVE = "Ese mes no tiene datos: la cuenta todavía no tenía actividad."
UNREADABLE = "No se ha podido calcular el borrador de ese trimestre: hay un dato que no se puede leer."

_BY_CODE: dict[str, tuple[str, str]] = {
    "invalid_period": ("invalid_params", INVALID_PERIOD),
    "period_in_future": ("invalid_params", FUTURE_PERIOD),
    "closing_not_found": ("no_data", NOT_ACTIVE),
    "quarter_too_large": ("invalid_params", TOO_LARGE),
    "unsupported_vat_rate": ("internal", UNREADABLE),
}


@contextmanager
def _as_tool_errors() -> Iterator[None]:
    """Traduce los errores de los servicios de la web al contrato de las herramientas; uno que no conocemos es `internal`, nunca su texto."""
    try:
        yield
    except ProblemError as error:
        code, message = _BY_CODE.get(
            error.code, ("internal", "No se ha podido completar la consulta. Inténtalo de nuevo.")
        )
        raise ToolFailure(code, message) from None


def build_handlers(pool: "ConnectionPool[Connection[DictRow]]", clock: Clock) -> dict[str, ToolHandler]:
    """Las lecturas disponibles. Los servicios se crean con el pool de la aplicación, que las variantes `*_on` no usan: la conexión es la de la herramienta."""
    closings = MonthlyClosingService(pool, clock)
    quarters = QuarterService(pool, clock)

    def resumen_mes(conn: "Connection[DictRow]", params: Any) -> dict[str, Any]:
        with _as_tool_errors():
            month = closings.month_on(conn, params.anio, params.mes)
        if not adapters.has_documents(month):
            raise ToolFailure("no_data", NO_DATA_MONTH)
        return adapters.month_summary(month, clock.now())

    def resumen_anio(conn: "Connection[DictRow]", params: Any) -> dict[str, Any]:
        with _as_tool_errors():
            months = closings.months_on(conn, params.anio)
        if not adapters.year_has_documents(months):
            raise ToolFailure("no_data", NO_DATA_YEAR)
        return adapters.year_summary(params.anio, months, clock.now())

    def borrador_trimestre(conn: "Connection[DictRow]", params: Any) -> dict[str, Any]:
        drafts: list[tuple[str, Any]] = []
        with _as_tool_errors():
            if params.modelo in ("303", "ambos"):
                drafts.append(("303", quarters.modelo_303_on(conn, params.anio, params.trimestre)))
            if params.modelo in ("130", "ambos"):
                drafts.append(("130", quarters.modelo_130_on(conn, params.anio, params.trimestre)))
        invoice_ids, expense_ids = adapters.document_ids(draft for _, draft in drafts)
        refs = repository.document_refs(conn, invoice_ids, expense_ids)
        return adapters.quarter_draft(params.anio, params.trimestre, drafts, refs, clock.now())

    def buscar_facturas(conn: "Connection[DictRow]", params: Any) -> dict[str, Any]:
        try:
            filters = adapters.search_filters(params)
        except adapters.FilterError as error:
            raise ToolFailure("invalid_params", str(error)) from None
        rows = repository.search_documents(conn, filters, params.limite + 1)
        totals = repository.search_totals(conn, filters)
        return adapters.search_result(rows, totals, params.limite, filters, clock.now())

    def gastos_por_categoria(conn: "Connection[DictRow]", params: Any) -> dict[str, Any]:
        try:
            start, end = adapters.period_bounds(params.anio, params.mes, params.trimestre, today_in_madrid(clock))
        except adapters.PeriodError as error:
            raise ToolFailure("invalid_params", str(error)) from None
        rows = repository.expenses_by_category(conn, start, end)
        if not rows:
            raise ToolFailure("no_data", NO_EXPENSES)
        return adapters.category_summary(params.anio, params.mes, params.trimestre, rows, clock.now())

    return {
        "buscar_facturas": buscar_facturas,
        "resumen_mes": resumen_mes,
        "resumen_anio": resumen_anio,
        "borrador_trimestre": borrador_trimestre,
        "gastos_por_categoria": gastos_por_categoria,
    }
