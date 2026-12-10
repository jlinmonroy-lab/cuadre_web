"""SPEC-W-015 §5.1 · Las reglas puras del documento de la base de conocimiento (D-04, D-13): todos los errores a la vez, con el campo."""

from datetime import date, datetime, timedelta
from typing import Any

import pytest

from cuadre.admin.kb_rules import FIELDS, MESSAGES, validate_kb_document
from cuadre.admin.limits import BODY_MAX, PUBLISHER_MAX, TITLE_MAX, URL_MAX
from cuadre.admin.types import RawKbDocument

TODAY = date(2026, 11, 17)


def official(**over: Any) -> RawKbDocument:
    values: dict[str, Any] = {
        "kind": "official",
        "title": "Ley del IVA, artículo 20",
        "publisher": "BOE",
        "url": "https://www.boe.es/buscar/act.php?id=BOE-A-1992-28740",
        "valid_as_of": "2026-10-18",
        "body": "Exenciones en operaciones interiores.",
    }
    return RawKbDocument(**{**values, **over})


def app_help(**over: Any) -> RawKbDocument:
    values: dict[str, Any] = {"kind": "app_help", "title": "Cómo emitir una factura", "body": "Pulsa Nueva factura."}
    return RawKbDocument(**{**values, **over})


def fields(raw: RawKbDocument, today: date = TODAY) -> list[str]:
    return [error.field for error in validate_kb_document(raw, today).errors]


# --- Documentos válidos ----------------------------------------------------------------------------------------------------------


def test_a_valid_official_document_is_normalized() -> None:
    result = validate_kb_document(
        official(title="  Ley del IVA  ", publisher=" BOE ", url=" https://www.boe.es/ley "), TODAY
    )
    assert result.errors == ()
    values = result.values
    assert values is not None
    assert (values.kind, values.title, values.publisher, values.url) == (
        "official",
        "Ley del IVA",
        "BOE",
        "https://www.boe.es/ley",
    )
    assert values.valid_as_of == date(2026, 10, 18)


def test_a_valid_app_help_document_has_no_publisher_nor_url() -> None:
    values = validate_kb_document(app_help(), TODAY).values
    assert values is not None
    assert (values.kind, values.publisher, values.url, values.valid_as_of) == ("app_help", None, None, None)


def test_empty_optional_texts_count_as_absent() -> None:
    values = validate_kb_document(app_help(publisher="   ", url="", valid_as_of=" "), TODAY).values
    assert values is not None
    assert (values.publisher, values.url, values.valid_as_of) == (None, None, None)


def test_the_body_is_kept_exactly_as_written() -> None:
    body = "  Primera línea.\r\n\tSegunda línea.\n"
    values = validate_kb_document(app_help(body=body), TODAY).values
    assert values is not None and values.body == body


def test_a_help_may_carry_a_validity_date_even_a_future_one_but_an_official_source_may_not() -> None:
    assert fields(app_help(valid_as_of="2099-01-01")) == []
    assert fields(official(valid_as_of="2099-01-01")) == ["valid_as_of"]


def test_the_validity_date_may_be_today_but_not_tomorrow() -> None:
    assert fields(official(valid_as_of=str(TODAY))) == []
    assert fields(official(valid_as_of=str(TODAY + timedelta(days=1)))) == ["valid_as_of"]


def test_a_date_object_is_accepted_and_a_datetime_is_not() -> None:
    assert fields(official(valid_as_of=date(2026, 10, 18))) == []
    assert fields(official(valid_as_of=datetime(2026, 10, 18, 12, 0))) == ["valid_as_of"]


# --- Documentos no válidos: el primer campo que falla (el que dice también la base de datos) --------------------------------------

INVALID = [
    ("title", app_help(title="   ")),
    ("title", app_help(title=None)),
    ("title", app_help(title="x" * (TITLE_MAX + 1))),
    ("title", app_help(title="dos\nlíneas")),
    ("title", app_help(title="\ttabulado")),  # `btrim` solo quita espacios: el tabulador es un carácter de control
    ("title", app_help(title="\x07campana")),
    ("kind", app_help(kind="otra")),
    ("kind", app_help(kind=None)),
    ("kind", app_help(kind="  ")),
    ("body", app_help(body="   ")),
    ("body", app_help(body=None)),
    ("body", app_help(body="")),
    ("body", app_help(body="x" * (BODY_MAX + 1))),
    ("body", app_help(body="control\x07")),
    ("body", app_help(body="control\x1b[0m")),
    ("body", app_help(body="eliminar\x7f")),
    ("publisher", official(publisher=None)),
    ("publisher", official(publisher="   ")),
    ("publisher", official(publisher="x" * (PUBLISHER_MAX + 1))),
    ("publisher", app_help(publisher="BOE")),
    ("url", official(url=None)),
    ("url", official(url="http://www.boe.es/ley")),
    ("url", official(url="https://usuario@www.boe.es/ley")),
    ("url", official(url="https://www.boe.es/con espacio")),
    ("url", official(url="https://")),
    ("url", official(url="ftp://www.boe.es")),
    ("url", official(url="https://" + "a" * URL_MAX + ".es")),
    ("url", app_help(url="https://www.boe.es")),
    ("valid_as_of", official(valid_as_of=None)),
    ("valid_as_of", official(valid_as_of="2099-01-01")),
    ("valid_as_of", official(valid_as_of="2026-13-40")),
    ("valid_as_of", official(valid_as_of="2026-02-30")),
    ("valid_as_of", official(valid_as_of="0000-01-01")),
    ("valid_as_of", official(valid_as_of="hoy")),
    ("valid_as_of", official(valid_as_of="2026-1-1")),
    (
        "valid_as_of",
        official(valid_as_of="20261018"),
    ),  # `date.fromisoformat` lo acepta; la regla (y el SQL) piden AAAA-MM-DD
    ("valid_as_of", official(valid_as_of="2026-W43-1")),
    ("valid_as_of", app_help(valid_as_of="01/02/2026")),
    ("valid_as_of", app_help(valid_as_of="2026-13-40")),
]


@pytest.mark.parametrize(("field", "raw"), INVALID, ids=[f"{f}-{n}" for n, (f, _) in enumerate(INVALID)])
def test_each_invalid_document_names_the_failing_field_first(field: str, raw: RawKbDocument) -> None:
    result = validate_kb_document(raw, TODAY)
    assert result.values is None
    assert result.errors and result.errors[0].field == field
    assert len(fields(raw)) == len(set(fields(raw))), "un campo no se repite"


def test_every_field_can_fail() -> None:
    assert {field for field, _ in INVALID} == set(FIELDS)


def test_all_the_errors_come_at_once_in_the_order_of_the_screen() -> None:
    raw = RawKbDocument(kind="official", title="", body="", publisher=None, url="http://x", valid_as_of="2099-01-01")
    assert fields(raw) == ["title", "body", "publisher", "url", "valid_as_of"]
    assert fields(RawKbDocument()) == ["title", "kind", "body"]


def test_with_an_unknown_kind_the_kind_dependent_checks_are_skipped() -> None:
    """Sin saber si es oficial o ayuda no se puede exigir ni prohibir el organismo y el enlace; el resto sí se juzga."""
    raw = RawKbDocument(kind="otra", title="T", body="B", publisher="BOE", url="http://x", valid_as_of="2099-01-01")
    assert fields(raw) == ["kind"]
    assert fields(RawKbDocument(kind="otra", title="T", body="B", valid_as_of="hoy")) == ["kind", "valid_as_of"]


def test_a_wrong_type_is_a_field_error_not_an_exception() -> None:
    raw = RawKbDocument(kind=1, title=123, body=["x"], publisher=True, url={"a": 1}, valid_as_of=2026)
    result = validate_kb_document(raw, TODAY)
    assert [e.field for e in result.errors] == list(FIELDS)
    assert {e.message for e in result.errors} == {MESSAGES["not_text"]}


def test_the_messages_never_repeat_what_was_received() -> None:
    secret = "SECRETO-NO-REPETIR"
    raw = RawKbDocument(
        kind=secret,
        title=secret * 40,
        body=secret + "\x07",
        publisher=secret * 20,
        url="http://" + secret,
        valid_as_of=secret,
    )
    for error in validate_kb_document(raw, TODAY).errors:
        assert secret not in error.message
    official_raw = official(title=secret * 40, publisher=secret * 20, url="http://" + secret, valid_as_of=secret)
    for error in validate_kb_document(official_raw, TODAY).errors:
        assert secret not in error.message


def test_a_help_with_text_that_is_only_line_breaks_is_accepted_like_the_database_does() -> None:
    """Mismo criterio que `btrim` en SQL: solo los espacios cuentan como «en blanco»."""
    assert fields(app_help(body="\n")) == []
    assert fields(app_help(body="  ")) == ["body"]


def test_tabs_and_carriage_returns_are_allowed_in_the_body_but_not_in_the_title() -> None:
    assert fields(app_help(body="a\tb\r\nc")) == []
    assert fields(app_help(title="a\tb")) == ["title"]
    assert fields(app_help(title="a\rb")) == ["title"]


def test_the_limits_are_inclusive() -> None:
    assert fields(app_help(title="x" * TITLE_MAX, body="y" * BODY_MAX)) == []
    assert fields(official(publisher="p" * PUBLISHER_MAX)) == []
    path = "https://a.es/" + "p" * (URL_MAX - len("https://a.es/"))
    assert len(path) == URL_MAX and fields(official(url=path)) == []
    assert fields(official(url=path + "p")) == ["url"]
