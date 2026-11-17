"""Búsqueda de cuentas por correo (SPEC-W-015 AC-02). Python puro.

La búsqueda es por trozo del correo, sin distinguir mayúsculas. El texto de la persona es **literal**: un `%`, un `_` o una barra invertida no
ensanchan la consulta ni la rompen. Se usa con `ILIKE %s ESCAPE '\\'` y el patrón como parámetro ligado, nunca pegado a la consulta.
"""

ESCAPE = "\\"


def escape_like(text: str) -> str:
    """Antepone la barra de escape a la barra, al `%` y al `_`."""
    return text.replace(ESCAPE, ESCAPE + ESCAPE).replace("%", ESCAPE + "%").replace("_", ESCAPE + "_")


def like_pattern(query: str | None) -> str | None:
    """El patrón `%trozo%` para `ILIKE`, o `None` si la búsqueda está vacía (sin espacios en los extremos)."""
    if query is None:
        return None
    text = query.strip()
    return f"%{escape_like(text)}%" if text else None
