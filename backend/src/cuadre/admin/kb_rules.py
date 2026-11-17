"""Validación de un documento de la base de conocimiento (SPEC-W-015 §5.1, D-04 y D-13). Python puro: `today` entra como parámetro.

Es el espejo de la comprobación de `app.kb_save_draft` (migración `20261117100200`): mismos criterios, mismo orden de campos (`title`, `kind`, `body`,
`publisher`, `url`, `valid_as_of`) y, en los detalles que pueden sorprender, la misma conducta: `btrim` solo quita espacios (no tabuladores ni saltos),
el texto no se recorta, y un texto solo de saltos de línea pasa. Una prueba compara las dos con los mismos casos. La diferencia es que aquí se devuelven
**todos** los errores a la vez, con el campo, y que un tipo equivocado (un número donde va un texto) es un error de campo y no una excepción.

Los mensajes están en español y **nunca repiten el valor recibido** (NFR-11).
"""

import re
from datetime import date, datetime

from cuadre.admin.limits import BODY_MAX, KINDS, PUBLISHER_MAX, TITLE_MAX, URL_MAX
from cuadre.admin.types import FieldError, KbResult, KbValues, RawKbDocument

FIELDS = ("title", "kind", "body", "publisher", "url", "valid_as_of")  # el orden de la pantalla y el del SQL

_BODY_LIMIT = f"{BODY_MAX:,}".replace(",", ".")

MESSAGES = {
    "not_text": "Debe ser un texto.",
    "title": f"Escribe un título de 1 a {TITLE_MAX} caracteres, en una sola línea.",
    "kind": "Elige el tipo: ayuda de la app o fuente oficial.",
    "body": f"Escribe el texto (hasta {_BODY_LIMIT} caracteres, sin caracteres de control).",
    "publisher": f"Indica el organismo de la fuente oficial (de 1 a {PUBLISHER_MAX} caracteres).",
    "publisher_forbidden": "Una ayuda de la app no lleva organismo.",
    "url": f"Escribe un enlace https válido, sin usuario ni espacios (hasta {URL_MAX} caracteres).",
    "url_forbidden": "Una ayuda de la app no lleva enlace.",
    "valid_as_of": "Escribe la fecha de vigencia como AAAA-MM-DD.",
    "valid_as_of_required": "Indica la fecha de vigencia de la fuente oficial.",
    "valid_as_of_future": "La vigencia no puede ser posterior a hoy.",
}

# Los mismos conjuntos que el SQL. El NUL no llega a la base de datos (el JSON con \u0000 se rechaza al leerlo), así que aquí también cuenta como control.
_TITLE_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_BODY_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_URL = re.compile(r"https://[^/@ \t\n\r\f\v]+(/[^ \t\n\r\f\v]*)?")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _optional(raw: object) -> tuple[str | None, bool]:
    """(el texto sin espacios en los extremos, o `None` si falta o queda vacío; ¿era un texto o estaba ausente?)."""
    if raw is None:
        return None, True
    if not isinstance(raw, str):
        return None, False
    return raw.strip(" ") or None, True


def _date(raw: object) -> tuple[date | None, str | None]:
    """(la fecha, o el código del mensaje si el valor no es una fecha)."""
    if isinstance(raw, datetime):
        return None, "valid_as_of"
    if isinstance(raw, date):
        return raw, None
    text, was_text = _optional(raw)
    if not was_text:
        return None, "not_text"
    if text is None:
        return None, None
    if _DATE.fullmatch(text) is None:
        return None, "valid_as_of"
    try:
        return date.fromisoformat(text), None
    except ValueError:
        return None, "valid_as_of"


def validate_kb_document(raw: RawKbDocument, today: date) -> KbResult:
    """El documento validado y normalizado, o **todos** los errores a la vez. `today` es la fecha de hoy en Madrid."""
    problems: dict[str, str] = {}

    title, title_is_text = _optional(raw.title)
    if not title_is_text:
        problems["title"] = "not_text"
    elif title is None or len(title) > TITLE_MAX or _TITLE_CONTROL.search(title):
        problems["title"] = "title"

    kind_text, kind_is_text = _optional(raw.kind)
    kind = kind_text if kind_text in KINDS else None
    if not kind_is_text:
        problems["kind"] = "not_text"
    elif kind is None:
        problems["kind"] = "kind"

    body = raw.body
    if body is not None and not isinstance(body, str):
        problems["body"] = "not_text"
        body = None
    elif not body or len(body) > BODY_MAX or not body.strip(" ") or _BODY_CONTROL.search(body):
        problems["body"] = "body"

    publisher, publisher_is_text = _optional(raw.publisher)
    url, url_is_text = _optional(raw.url)
    if not publisher_is_text:
        problems["publisher"] = "not_text"
    if not url_is_text:
        problems["url"] = "not_text"
    # Lo que se exige o se prohíbe depende del tipo: con un tipo no válido no se puede juzgar.
    if kind == "official":
        if publisher_is_text and (publisher is None or len(publisher) > PUBLISHER_MAX):
            problems["publisher"] = "publisher"
        if url_is_text and (url is None or len(url) > URL_MAX or _URL.fullmatch(url) is None):
            problems["url"] = "url"
    elif kind == "app_help":
        if publisher is not None:
            problems["publisher"] = "publisher_forbidden"
        if url is not None:
            problems["url"] = "url_forbidden"

    valid_as_of, date_problem = _date(raw.valid_as_of)
    if date_problem is not None:
        problems["valid_as_of"] = date_problem
    elif kind == "official":
        if valid_as_of is None:
            problems["valid_as_of"] = "valid_as_of_required"
        elif valid_as_of > today:
            problems["valid_as_of"] = "valid_as_of_future"

    if problems:
        errors = tuple(FieldError(field, MESSAGES[problems[field]]) for field in FIELDS if field in problems)
        return KbResult(None, errors)

    assert title is not None and kind is not None and isinstance(body, str)
    values = KbValues(
        kind=kind,
        title=title,
        body=body,
        publisher=publisher if kind == "official" else None,
        url=url if kind == "official" else None,
        valid_as_of=valid_as_of,
    )
    return KbResult(values, ())
