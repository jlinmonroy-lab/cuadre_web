"""SPEC-W-015 AC-12 a AC-18 · Documentos de la base de conocimiento por la API: crear, guardar, versionar, publicar, retirar, descartar y el tope."""

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from psycopg import Connection
from psycopg.rows import DictRow

from tests.admin.conftest import Api, help_doc, official_doc

DOCUMENT_FIELDS = {
    "id", "document_key", "version", "kind", "title", "publisher", "valid_as_of", "status", "updated_at",
    "url", "body", "created_at", "published_at", "retired_at",
}  # fmt: skip
SUMMARY_FIELDS = {"id", "document_key", "version", "kind", "title", "publisher", "valid_as_of", "status", "updated_at"}
UNKNOWN = "00000000-0000-4000-8000-0000000000aa"


def url(doc_id: str, action: str = "") -> str:
    return f"/api/admin/knowledge/{doc_id}{action}"


def get_doc(api: Api, doc_id: str) -> dict[str, Any]:
    response = api.admin("GET", url(doc_id))
    assert response.status_code == 200, response.text
    document: dict[str, Any] = response.json()
    return document


def fields_of(response: Any) -> list[str]:
    assert response.status_code == 422 and response.json()["code"] == "invalid_kb_document", response.text
    return [f["field"] for f in response.json()["fields"]]


# --- AC-12 · crear y leer -------------------------------------------------------------------------------------------------------


def test_an_official_source_is_created_as_version_one_draft(api: Api) -> None:
    response = api.admin(
        "POST", "/api/admin/knowledge", json=official_doc(title="  Reglamento de facturación  ", publisher=" BOE ")
    )
    assert response.status_code == 201 and response.headers["cache-control"] == "private, no-store"
    document = response.json()
    assert set(document) == DOCUMENT_FIELDS
    assert (document["version"], document["status"], document["kind"]) == (1, "draft", "official")
    assert (document["title"], document["publisher"], document["valid_as_of"]) == (
        "Reglamento de facturación",
        "BOE",
        "2026-09-01",
    )
    assert document["published_at"] is None and document["retired_at"] is None
    assert get_doc(api, document["id"]) == document


def test_a_help_document_has_no_publisher_url_nor_date(api: Api) -> None:
    document = api.create_doc()
    assert (document["kind"], document["publisher"], document["url"], document["valid_as_of"]) == (
        "app_help",
        None,
        None,
        None,
    )


def test_the_list_has_no_text_and_can_be_filtered_by_status(api: Api) -> None:
    draft, published = api.create_doc(), api.create_doc()
    api.publish(published["id"])
    everything = api.admin("GET", "/api/admin/knowledge")
    assert everything.status_code == 200 and everything.headers["cache-control"] == "private, no-store"
    rows = {row["id"]: row for row in everything.json()}
    assert draft["id"] in rows and published["id"] in rows
    assert all(set(row) == SUMMARY_FIELDS for row in rows.values()), "la lista no lleva el texto ni la URL"
    only_published = {
        row["id"] for row in api.admin("GET", "/api/admin/knowledge", params={"status": "published"}).json()
    }
    assert published["id"] in only_published and draft["id"] not in only_published
    assert api.admin("GET", "/api/admin/knowledge", params={"status": "archived"}).status_code == 422


def test_the_list_is_the_most_recent_first_and_has_at_most_two_hundred(api: Api, filler: Callable[[int], str]) -> None:
    filler(205)  # publicados de relleno: la lista corta en 200
    mine = api.create_doc()
    rows = api.admin("GET", "/api/admin/knowledge").json()
    assert len(rows) == 200 and rows[0]["id"] == mine["id"], "lo más reciente va primero"
    updated = [r["updated_at"] for r in rows]
    assert updated == sorted(updated, reverse=True)


# --- AC-13 · documentos no válidos ----------------------------------------------------------------------------------------------


def test_every_failing_field_comes_at_once_in_the_order_of_the_screen(api: Api) -> None:
    body = {
        "kind": "official",
        "title": "",
        "body": "",
        "publisher": None,
        "url": "http://x",
        "valid_as_of": "2099-01-01",
    }
    response = api.admin("POST", "/api/admin/knowledge", json=body)
    assert fields_of(response) == ["title", "body", "publisher", "url", "valid_as_of"]
    assert all(f["message"] for f in response.json()["fields"])
    assert api.admin("GET", "/api/admin/knowledge", params={"status": "draft"}).status_code == 200


def test_wrong_types_are_field_errors_and_not_a_generic_validation_error(api: Api) -> None:
    response = api.admin(
        "POST",
        "/api/admin/knowledge",
        json={"kind": 1, "title": 123, "body": ["x"], "publisher": True, "url": {}, "valid_as_of": 2026},
    )
    assert fields_of(response) == ["title", "kind", "body", "publisher", "url", "valid_as_of"]
    assert {f["message"] for f in response.json()["fields"]} == {"Debe ser un texto."}


def test_an_empty_body_reports_what_is_missing(api: Api) -> None:
    assert fields_of(api.admin("POST", "/api/admin/knowledge", json={})) == ["title", "kind", "body"]


def test_unknown_fields_are_ignored(api: Api) -> None:
    document = api.create_doc(extra="no cuenta", otro={"a": 1})
    assert set(document) == DOCUMENT_FIELDS


@pytest.mark.parametrize("payload", [[], "texto", 7, None])
def test_a_body_that_is_not_an_object_is_a_generic_validation_error(api: Api, payload: Any) -> None:
    response = api.admin("POST", "/api/admin/knowledge", json=payload)
    assert (response.status_code, response.json()["code"]) == (422, "validation_error")


def test_a_url_that_the_contract_with_the_agent_would_reject_is_refused_at_saving(api: Api) -> None:
    """Pasa la regla del enlace (https, sin espacios ni usuario) pero el puerto no es válido: se rechaza aquí y no al publicar."""
    response = api.admin("POST", "/api/admin/knowledge", json=official_doc(url="https://www.boe.es:99999/ley"))
    assert fields_of(response) == ["url"]


def test_an_invalid_document_leaves_nothing_behind(api: Api, admin: Connection[DictRow]) -> None:
    title = f"No debe guardarse {uuid.uuid4().hex}"
    assert api.admin("POST", "/api/admin/knowledge", json=official_doc(title=title, publisher=None)).status_code == 422
    row = admin.execute("select count(*) as n from public.kb_documents where title = %s", (title,)).fetchone()
    assert row is not None and row["n"] == 0


# --- Guardar cambios de un borrador ---------------------------------------------------------------------------------------------


def test_a_draft_can_be_saved_again_and_keeps_its_identity(api: Api) -> None:
    draft = api.create_doc()
    response = api.admin("PUT", url(draft["id"]), json=official_doc(title="Otro título", body="Otro texto"))
    assert response.status_code == 200
    saved = response.json()
    assert (saved["id"], saved["document_key"], saved["version"], saved["status"]) == (
        draft["id"],
        draft["document_key"],
        1,
        "draft",
    )
    assert (saved["title"], saved["body"], saved["kind"], saved["publisher"]) == (
        "Otro título",
        "Otro texto",
        "official",
        "BOE",
    )


def test_saving_validates_every_field_again(api: Api) -> None:
    draft = api.create_doc()
    assert fields_of(api.admin("PUT", url(draft["id"]), json={"kind": "official", "title": "T", "body": "B"})) == [
        "publisher",
        "url",
        "valid_as_of",
    ]
    assert get_doc(api, draft["id"])["title"] == draft["title"], "lo no válido no cambia nada"


def test_a_published_document_cannot_be_saved_and_the_state_is_judged_before_the_content(api: Api) -> None:
    draft = api.create_doc()
    api.publish(draft["id"])
    for body in (help_doc(), {}):  # con un texto válido y con uno no válido: primero cuenta el estado
        response = api.admin("PUT", url(draft["id"]), json=body)
        assert (response.status_code, response.json()["code"]) == (409, "kb_wrong_state")
    assert get_doc(api, draft["id"])["title"] == draft["title"]


# --- AC-14 y AC-16 · publicar y nueva versión -----------------------------------------------------------------------------------


def test_publishing_returns_the_document_and_the_state_of_the_synchronization(api: Api) -> None:
    before = api.sync_state()
    draft = api.create_doc()
    result = api.publish(draft["id"])
    assert set(result) == {"document", "sync"}
    assert (result["document"]["status"], result["document"]["version"]) == ("published", 1)
    assert result["document"]["published_at"] is not None
    assert result["sync"]["revision"] == before["revision"] + 1 and result["sync"]["status"] == "synced"
    assert api.sync_state() == result["sync"]


def test_a_new_version_is_published_replacing_the_previous_one(api: Api) -> None:
    first = api.create_doc()
    api.publish(first["id"])

    created = api.admin("POST", url(first["id"], "/new-version"))
    assert created.status_code == 201 and created.headers["cache-control"] == "private, no-store"
    second = created.json()
    assert (second["status"], second["version"], second["document_key"]) == ("draft", 2, first["document_key"])
    assert (second["title"], second["body"]) == (first["title"], first["body"]), "es una copia de la versión publicada"
    again = api.admin("POST", url(first["id"], "/new-version"))
    assert (again.status_code, again.json()["code"]) == (409, "kb_wrong_state"), (
        "con un borrador abierto no hay otra versión"
    )

    assert api.admin("PUT", url(second["id"]), json=help_doc(title="Versión dos")).status_code == 200
    api.publish(second["id"])
    old, new = get_doc(api, first["id"]), get_doc(api, second["id"])
    assert (old["status"], new["status"]) == ("retired", "published")
    assert old["retired_at"] == new["published_at"], "se retira y se publica en el mismo instante"
    published = [
        r
        for r in api.admin("GET", "/api/admin/knowledge", params={"status": "published"}).json()
        if r["document_key"] == first["document_key"]
    ]
    assert [r["version"] for r in published] == [2]


def test_a_retired_document_can_get_a_new_version_too(api: Api) -> None:
    first = api.create_doc()
    api.publish(first["id"])
    assert api.admin("POST", url(first["id"], "/retire")).status_code == 200
    third = api.admin("POST", url(first["id"], "/new-version"))
    assert third.status_code == 201 and third.json()["version"] == 2


def test_a_draft_cannot_get_a_new_version(api: Api) -> None:
    draft = api.create_doc()
    response = api.admin("POST", url(draft["id"], "/new-version"))
    assert (response.status_code, response.json()["code"]) == (409, "kb_wrong_state")


# --- AC-17 · retirar y descartar ------------------------------------------------------------------------------------------------


def test_retiring_a_published_document(api: Api) -> None:
    draft = api.create_doc()
    api.publish(draft["id"])
    before = api.sync_state()
    response = api.admin("POST", url(draft["id"], "/retire"))
    assert response.status_code == 200
    result = response.json()
    assert (result["document"]["status"], result["document"]["retired_at"] is not None) == ("retired", True)
    assert result["sync"]["revision"] == before["revision"] + 1 and result["sync"]["status"] == "synced"


def test_discarding_a_draft_removes_it_and_does_not_change_the_revision(api: Api) -> None:
    draft = api.create_doc()
    before = api.sync_state()
    response = api.admin("POST", url(draft["id"], "/discard"))
    assert (
        response.status_code == 204
        and response.content == b""
        and response.headers["cache-control"] == "private, no-store"
    )
    assert api.admin("GET", url(draft["id"])).status_code == 404
    assert api.sync_state() == before


@pytest.mark.parametrize(
    ("action", "needs"),
    [("/discard", "published"), ("/publish", "published"), ("/retire", "draft"), ("/retire", "retired")],
)
def test_an_action_from_the_wrong_state_is_409_and_changes_nothing(api: Api, action: str, needs: str) -> None:
    document = api.create_doc()
    if needs in {"published", "retired"}:
        api.publish(document["id"])
    if needs == "retired":
        api.admin("POST", url(document["id"], "/retire"))
    before = get_doc(api, document["id"])
    response = api.admin("POST", url(document["id"], action))
    assert (response.status_code, response.json()["code"]) == (409, "kb_wrong_state")
    assert get_doc(api, document["id"]) == before


@pytest.mark.parametrize(
    ("method", "action"),
    [
        ("GET", ""),
        ("PUT", ""),
        ("POST", "/new-version"),
        ("POST", "/discard"),
        ("POST", "/publish"),
        ("POST", "/retire"),
    ],
)
def test_an_unknown_document_is_404(api: Api, method: str, action: str) -> None:
    response = api.admin(method, url(UNKNOWN, action), json=help_doc() if method == "PUT" else None)
    assert (response.status_code, response.json()["code"]) == (404, "kb_not_found")


def test_a_malformed_document_id_is_a_422(api: Api) -> None:
    response = api.admin("GET", "/api/admin/knowledge/no-es-uuid")
    assert (response.status_code, response.json()["code"]) == (422, "validation_error")


# --- AC-18 · tope de documentos publicados --------------------------------------------------------------------------------------


def test_the_limit_is_two_hundred_published_documents(api: Api, filler: Callable[[int], str]) -> None:
    filler(199)
    last, extra = api.create_doc(), api.create_doc()
    assert api.publish(last["id"])["document"]["status"] == "published", "el documento 200 cabe"
    before = api.sync_state()
    response = api.admin("POST", url(extra["id"], "/publish"))
    assert (response.status_code, response.json()["code"]) == (422, "kb_limit_reached")
    assert get_doc(api, extra["id"])["status"] == "draft" and api.sync_state() == before, "no cambia nada"

    again = api.admin("POST", url(last["id"], "/new-version")).json()
    assert api.publish(again["id"])["document"]["version"] == 2, "una versión nueva sustituye a la anterior y no suma"
