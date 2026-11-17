"""SPEC-W-015 AC-02 y §5.4 · La búsqueda literal de cuentas y la instantánea que se envía al agente (puras)."""

import uuid
from datetime import date
from typing import Any

import pytest

from cuadre.admin.search import escape_like, like_pattern
from cuadre.admin.snapshot import build_snapshot

# --- Búsqueda -------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "escaped"),
    [
        ("ana", "ana"),
        ("100%", "100\\%"),
        ("a_b", "a\\_b"),
        ("a\\b", "a\\\\b"),
        ("%_\\", "\\%\\_\\\\"),
        ("o'brien", "o'brien"),
        ('a"b', 'a"b'),
        ("", ""),
    ],
)
def test_the_special_characters_of_like_are_escaped(text: str, escaped: str) -> None:
    assert escape_like(text) == escaped


def test_the_pattern_wraps_the_escaped_text_and_ignores_the_ends() -> None:
    assert like_pattern("  ana_  ") == "%ana\\_%"
    assert like_pattern("%") == "%\\%%"


@pytest.mark.parametrize("empty", [None, "", "   ", "\t"])
def test_an_empty_search_has_no_pattern(empty: str | None) -> None:
    assert like_pattern(empty) is None


# --- Instantánea ----------------------------------------------------------------------------------------------------------------


def row(key: uuid.UUID, **over: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "document_key": key,
        "version": 1,
        "kind": "app_help",
        "title": "Título",
        "publisher": None,
        "url": None,
        "valid_as_of": None,
        "body": "Texto",
    }
    return {**values, **over}


def test_the_snapshot_has_the_revision_and_the_contract_fields() -> None:
    key = uuid.UUID("a4000000-0000-4000-8000-000000000001")
    snapshot = build_snapshot(
        7,
        [
            row(
                key,
                version=2,
                kind="official",
                publisher="BOE",
                url="https://www.boe.es/x",
                valid_as_of=date(2026, 9, 1),
            )
        ],
    )
    assert snapshot == {
        "revision": 7,
        "documents": [
            {
                "id": "a4000000-0000-4000-8000-000000000001",
                "version": 2,
                "kind": "official",
                "title": "Título",
                "publisher": "BOE",
                "url": "https://www.boe.es/x",
                "valid_as_of": "2026-09-01",
                "body": "Texto",
            }
        ],
    }


def test_the_documents_are_sorted_by_id_so_two_sends_of_a_revision_are_identical() -> None:
    keys = [uuid.UUID(int=n) for n in (30, 10, 20)]
    shuffled = build_snapshot(3, [row(k) for k in keys])
    again = build_snapshot(3, [row(k) for k in reversed(keys)])
    assert [d["id"] for d in shuffled["documents"]] == sorted(str(k) for k in keys)
    assert shuffled == again


def test_an_empty_snapshot_empties_the_base() -> None:
    assert build_snapshot(8, []) == {"revision": 8, "documents": []}


def test_the_optional_fields_are_none_not_missing() -> None:
    (document,) = build_snapshot(1, [row(uuid.uuid4())])["documents"]
    assert document["publisher"] is None and document["url"] is None and document["valid_as_of"] is None
