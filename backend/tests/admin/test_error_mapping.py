"""SPEC-W-015 D-12 · La traducción de los errores de la base de datos a `problem+json` y el cursor opaco de las cuentas."""

import base64
import json
import uuid
from datetime import UTC, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from cuadre.admin import cursor
from cuadre.admin.kb_rules import FIELDS, MESSAGES
from cuadre.admin.repository import translate_db_error
from cuadre.core.errors import ProblemError


def error(sqlstate: str | None, message: str | None = None, detail: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(sqlstate=sqlstate, diag=SimpleNamespace(message_primary=message, message_detail=detail))


@pytest.mark.parametrize(
    ("message", "status", "code"),
    [
        ("cannot_modify_self", 409, "cannot_modify_self"),
        ("target_not_found", 404, "target_not_found"),
        ("last_admin", 409, "last_admin"),
        ("kb_not_found", 404, "kb_not_found"),
        ("kb_wrong_state", 409, "kb_wrong_state"),
        ("kb_limit_reached", 422, "kb_limit_reached"),
    ],
)
def test_each_stable_code_of_the_functions_has_its_status(message: str, status: int, code: str) -> None:
    problem = translate_db_error(error("P0001", message))  # type: ignore[arg-type]
    assert isinstance(problem, ProblemError)
    assert (problem.status, problem.code) == (status, code)


def test_a_missing_privilege_is_a_403_forbidden() -> None:
    problem = translate_db_error(error("42501", "insufficient_privilege"))  # type: ignore[arg-type]
    assert problem is not None and (problem.status, problem.code) == (403, "forbidden")


@pytest.mark.parametrize("field", FIELDS)
def test_an_invalid_document_names_the_field_the_database_reported(field: str) -> None:
    problem = translate_db_error(error("P0001", "invalid_kb_document", field))  # type: ignore[arg-type]
    assert problem is not None and (problem.status, problem.code) == (422, "invalid_kb_document")
    assert problem.extra == {"fields": [{"field": field, "message": MESSAGES[field]}]}


def test_a_body_that_is_not_an_object_is_reported_as_values() -> None:
    problem = translate_db_error(error("P0001", "invalid_kb_document", "values"))  # type: ignore[arg-type]
    assert problem is not None and problem.extra is not None
    assert [f["field"] for f in problem.extra["fields"]] == ["values"]


@pytest.mark.parametrize("detail", [None, "", "otro", "title; drop table", "TITLE"])
def test_an_unknown_field_in_the_detail_is_not_invented(detail: str | None) -> None:
    assert translate_db_error(error("P0001", "invalid_kb_document", detail)) is None  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("sqlstate", "message"),
    [
        ("P0001", "invalid_sync_revision"),  # errores de construcción (D-12): 500, no un problema de la persona
        ("P0001", "invalid_sync_error"),
        ("P0001", "kb_document_immutable"),
        ("P0001", "algo_desconocido"),
        ("P0001", None),
        ("23505", "kb_one_published_per_key"),
        ("23514", None),
        ("22P02", None),
        (None, None),
    ],
)
def test_what_is_not_recognized_is_not_translated(sqlstate: str | None, message: str | None) -> None:
    assert translate_db_error(error(sqlstate, message)) is None  # type: ignore[arg-type]


def test_the_problems_never_repeat_what_the_person_sent() -> None:
    secret = "SECRETO-NO-REPETIR"
    for message in ("kb_wrong_state", "kb_not_found", "kb_limit_reached", "cannot_modify_self", "target_not_found"):
        problem = translate_db_error(error("P0001", message, secret))  # type: ignore[arg-type]
        assert problem is not None and secret not in f"{problem.title} {problem.detail}"


# --- Cursor ---------------------------------------------------------------------------------------------------------------------

POSITION = (datetime(2026, 11, 17, 10, 30, 5, 123456, tzinfo=UTC), uuid.UUID("a4000000-0000-4000-8000-000000000001"))


def b64(payload: object) -> str:
    return base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")


def test_the_cursor_round_trips_to_the_microsecond_and_is_url_safe() -> None:
    text = cursor.encode(POSITION)
    assert text.replace("-", "").replace("_", "").isalnum() and len(text) <= 200
    assert cursor.decode(text) == POSITION


def test_a_cursor_in_another_time_zone_decodes_to_the_same_instant() -> None:
    madrid = timezone(timedelta(hours=1))
    local = (POSITION[0].astimezone(madrid), POSITION[1])
    decoded = cursor.decode(cursor.encode(local))
    assert decoded == POSITION and decoded[0].utcoffset() == timedelta(0)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "no es un cursor",
        "a" * 201,
        "!!!!",
        b64([]),
        b64("texto"),
        b64({}),
        b64({"c": "2026-11-17T10:30:05+00:00"}),
        b64({"c": "2026-11-17T10:30:05+00:00", "i": "a4000000-0000-4000-8000-000000000001", "x": 1}),
        b64({"c": 1, "i": "a4000000-0000-4000-8000-000000000001"}),
        b64({"c": "2026-11-17T10:30:05", "i": "a4000000-0000-4000-8000-000000000001"}),  # sin zona horaria
        b64({"c": "ayer", "i": "a4000000-0000-4000-8000-000000000001"}),
        b64({"c": "2026-11-17T10:30:05+00:00", "i": "no-es-uuid"}),
        b64(
            {"c": "2026-11-17T10:30:05+00:00", "i": "A4000000-0000-4000-8000-000000000001"}
        ),  # el uuid se escribe en minúsculas
        b64({"c": "2026-11-17T10:30:05+00:00", "i": "a40000000000400080000000000000001"}),
    ],
)
def test_a_malformed_cursor_is_a_422_invalid_cursor(text: str) -> None:
    with pytest.raises(ProblemError) as caught:
        cursor.decode(text)
    assert (caught.value.status, caught.value.code) == (422, "invalid_cursor")
