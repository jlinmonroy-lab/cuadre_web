"""SPEC-W-015 §5.1 · Las reglas puras de Python y la comprobación de `app.kb_save_draft` dicen lo mismo.

Mismos casos, dos jueces: para cada documento, el primer campo que señalan las reglas puras tiene que ser el que devuelve la función SQL en el `DETAIL` de
`invalid_kb_document`, y si uno lo da por bueno, el otro también. Es lo que impide que las dos comprobaciones se separen en silencio. Cada caso corre en una
transacción de la conexión de administrador que se deshace.
"""

import json
from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
import pytest
from psycopg import Connection
from psycopg.rows import DictRow
from psycopg.types.json import Jsonb

from cuadre.admin.kb_rules import FIELDS, validate_kb_document
from cuadre.admin.limits import BODY_MAX, PUBLISHER_MAX, TITLE_MAX, URL_MAX
from cuadre.admin.types import RawKbDocument
from tests.admin.test_kb_rules import INVALID, app_help, official
from tests.support import Cast

MADRID_TODAY = datetime.now(ZoneInfo("Europe/Madrid")).date()
YESTERDAY = str(MADRID_TODAY - timedelta(days=1))

EXTRA: list[tuple[str, RawKbDocument]] = [
    # --- válidos en las dos
    ("ok-official", official(valid_as_of=YESTERDAY)),
    ("ok-help", app_help()),
    ("ok-help-future-date", app_help(valid_as_of="2099-01-01")),
    ("ok-help-with-date", app_help(valid_as_of="2020-02-29")),
    ("ok-today", official(valid_as_of=str(MADRID_TODAY))),
    (
        "ok-trimmed-fields",
        official(
            title="  Título  ",
            publisher=" BOE ",
            url=" https://www.boe.es/x ",
            valid_as_of=f" {YESTERDAY} ",
            kind=" official ",
        ),
    ),
    ("ok-body-is-only-a-line-break", app_help(body="\n")),
    ("ok-body-tabs-and-crlf", app_help(body="a\tb\r\nc")),
    ("ok-nbsp-is-not-a-space", app_help(title=" título")),
    ("ok-unicode-url", official(url="https://ñandú.es/ü?x=1#y")),
    ("ok-url-with-port", official(url="https://www.boe.es:8443/ley")),
    ("ok-200-emoji-title", app_help(title="😀" * TITLE_MAX)),
    ("ok-max-body", app_help(body="x" * BODY_MAX)),
    ("ok-max-publisher", official(publisher="p" * PUBLISHER_MAX)),
    ("ok-max-url", official(url="https://a.es/" + "p" * (URL_MAX - len("https://a.es/")))),
    # --- no válidos en las dos
    ("bad-201-emoji-title", app_help(title="😀" * (TITLE_MAX + 1))),
    ("bad-tomorrow", official(valid_as_of=str(MADRID_TODAY + timedelta(days=1)))),
    ("bad-kind-case", app_help(kind="Official")),
    ("bad-title-trailing-newline", app_help(title="título\n")),
    ("bad-title-del", app_help(title="tí\x7ftulo")),
    ("bad-body-only-spaces", app_help(body="   ")),
    ("bad-body-esc", app_help(body="a\x1bb")),
    ("bad-url-trailing-tab", official(url="https://www.boe.es/x\t")),
    ("bad-url-501", official(url="https://a.es/" + "p" * (URL_MAX - len("https://a.es/") + 1))),
    ("bad-url-no-host", official(url="https:///x")),
    ("bad-url-at-in-host", official(url="https://a@b.es/x")),
    ("bad-fullwidth-digits", official(valid_as_of="２０２６-10-18")),
    ("bad-date-with-time", official(valid_as_of="2026-10-18T00:00:00")),
    ("bad-leap-day", official(valid_as_of="2026-02-29")),
    ("bad-publisher-in-help", app_help(publisher="x")),
    ("bad-publisher-after-trim", official(publisher="   ")),
]

CASES: list[tuple[str, RawKbDocument]] = [
    (f"invalid-{n}-{field}", raw) for n, (field, raw) in enumerate(INVALID)
] + EXTRA


@pytest.fixture
def first_sql_error(admin: Connection[DictRow], cast: Cast) -> Iterator[Callable[[dict[str, Any]], str | None]]:
    """`first_sql_error(valores)` llama a `app.kb_save_draft` como administrador y devuelve el campo que dice la base, o `None` si lo acepta."""
    with admin.transaction(force_rollback=True):
        subject = str(cast.adan.id)
        claims = {"aud": "authenticated", "role": "authenticated", "sub": subject}
        admin.execute("SET LOCAL ROLE authenticated")
        admin.execute(
            "SELECT set_config('request.jwt.claims', %s, true), set_config('request.jwt.claim.sub', %s, true)",
            (json.dumps(claims), subject),
        )

        def run(values: dict[str, Any]) -> str | None:
            try:
                with admin.transaction():  # punto de guardado: un error no aborta la transacción exterior
                    admin.execute("select app.kb_save_draft(null, %s)", (Jsonb(values),))
            except psycopg.errors.RaiseException as exc:
                assert exc.diag.message_primary == "invalid_kb_document", exc.diag.message_primary
                return exc.diag.message_detail
            return None

        yield run


def as_values(raw: RawKbDocument) -> dict[str, Any]:
    return {field: getattr(raw, field) for field in FIELDS if getattr(raw, field) is not None}


@pytest.mark.parametrize(("name", "raw"), CASES, ids=[name for name, _ in CASES])
def test_python_and_sql_agree_on_the_first_failing_field(
    first_sql_error: Callable[[dict[str, Any]], str | None], name: str, raw: RawKbDocument
) -> None:
    result = validate_kb_document(raw, MADRID_TODAY)
    python_says = result.errors[0].field if result.errors else None
    assert first_sql_error(as_values(raw)) == python_says, f"{name}: Python dice {python_says!r}"


def test_the_cases_cover_valid_and_invalid_documents_and_every_field() -> None:
    results = [validate_kb_document(raw, MADRID_TODAY) for _, raw in CASES]
    assert any(r.values is not None for r in results) and any(r.errors for r in results)
    assert {r.errors[0].field for r in results if r.errors} == set(FIELDS)


def test_a_date_object_means_the_same_as_its_iso_text() -> None:
    assert validate_kb_document(official(valid_as_of=date(2026, 10, 18)), MADRID_TODAY) == validate_kb_document(
        official(valid_as_of="2026-10-18"), MADRID_TODAY
    )
