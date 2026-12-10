"""SPEC-W-015 §5.3 · El contrato de la API de administración tal como lo publica el OpenAPI: las 14 operaciones, sus respuestas y sus modelos."""

from typing import Any

import pytest
from fastapi import FastAPI

from tests.admin.test_accounts_api import ACCOUNT_FIELDS
from tests.admin.test_kb_api import DOCUMENT_FIELDS, SUMMARY_FIELDS

AUTH = {"401", "403"}

# operation_id -> (método, ruta, respuesta de éxito, respuestas de error que debe declarar)
OPERATIONS: dict[str, tuple[str, str, str, set[str]]] = {
    "list_accounts": ("get", "/api/admin/accounts", "200", AUTH | {"422"}),
    "set_account_role": ("post", "/api/admin/accounts/{account_id}/role", "200", AUTH | {"404", "409", "422"}),
    "set_account_status": ("post", "/api/admin/accounts/{account_id}/status", "200", AUTH | {"404", "409", "422"}),
    "list_account_activity": ("get", "/api/admin/activity", "200", AUTH | {"422"}),
    "list_kb_documents": ("get", "/api/admin/knowledge", "200", AUTH | {"422"}),
    "get_kb_document": ("get", "/api/admin/knowledge/{document_id}", "200", AUTH | {"404", "422"}),
    "create_kb_document": ("post", "/api/admin/knowledge", "201", AUTH | {"422"}),
    "update_kb_document": ("put", "/api/admin/knowledge/{document_id}", "200", AUTH | {"404", "409", "422"}),
    "create_kb_version": (
        "post",
        "/api/admin/knowledge/{document_id}/new-version",
        "201",
        AUTH | {"404", "409", "422"},
    ),
    "discard_kb_document": ("post", "/api/admin/knowledge/{document_id}/discard", "204", AUTH | {"404", "409", "422"}),
    "publish_kb_document": ("post", "/api/admin/knowledge/{document_id}/publish", "200", AUTH | {"404", "409", "422"}),
    "retire_kb_document": ("post", "/api/admin/knowledge/{document_id}/retire", "200", AUTH | {"404", "409", "422"}),
    "get_kb_sync": ("get", "/api/admin/knowledge-sync", "200", AUTH),
    "sync_knowledge": ("post", "/api/admin/knowledge-sync", "200", AUTH),
}


@pytest.fixture
def schema(app: FastAPI) -> dict[str, Any]:
    document: dict[str, Any] = app.openapi()
    return document


def admin_operations(schema: dict[str, Any]) -> dict[str, tuple[str, str, dict[str, Any]]]:
    return {
        op["operationId"]: (method, path, op)
        for path, methods in schema["paths"].items()
        if path.startswith("/api/admin/")
        for method, op in methods.items()
    }


def test_the_admin_api_has_exactly_these_fourteen_operations(schema: dict[str, Any]) -> None:
    found = admin_operations(schema)
    assert set(found) == set(OPERATIONS)
    for operation_id, (method, path, success, errors) in OPERATIONS.items():
        found_method, found_path, op = found[operation_id]
        assert (found_method, found_path) == (method, path), operation_id
        assert {success} | errors <= set(op["responses"]), (
            f"{operation_id}: faltan respuestas {({success} | errors) - set(op['responses'])}"
        )


def test_every_operation_is_tagged_admin_and_has_a_summary(schema: dict[str, Any]) -> None:
    for operation_id, (_, _, op) in admin_operations(schema).items():
        assert op["tags"] == ["admin"] and op["summary"], operation_id


def test_the_admin_api_only_speaks_json(schema: dict[str, Any]) -> None:
    """Ni subidas de archivos ni flujos: es una función de Vercel (ADR-0016)."""
    for operation_id, (_, _, op) in admin_operations(schema).items():
        media = set(op.get("requestBody", {}).get("content", {}))
        for response in op["responses"].values():
            media |= set(response.get("content", {}))
        assert media <= {"application/json"}, f"{operation_id}: {media}"


def test_discarding_has_no_body_and_creating_returns_201(schema: dict[str, Any]) -> None:
    ops = admin_operations(schema)
    assert "content" not in ops["discard_kb_document"][2]["responses"]["204"]
    for operation_id in ("create_kb_document", "create_kb_version"):
        assert "201" in ops[operation_id][2]["responses"] and "200" not in ops[operation_id][2]["responses"]


def test_the_models_published_in_the_schema(schema: dict[str, Any]) -> None:
    components = schema["components"]["schemas"]
    assert set(components["Account"]["properties"]) == ACCOUNT_FIELDS
    assert set(components["KbDocumentSummary"]["properties"]) == SUMMARY_FIELDS
    assert set(components["KbDocument"]["properties"]) == DOCUMENT_FIELDS
    assert set(components["KbDocumentInput"]["properties"]) == {
        "kind",
        "title",
        "body",
        "publisher",
        "url",
        "valid_as_of",
    }
    assert set(components["KbPublishResult"]["properties"]) == {"document", "sync"}
    assert components["KbSync"]["properties"]["status"]["enum"] == ["synced", "pending"]
    assert set(components["RoleInput"]["properties"]["role"]["enum"]) == {"usuario", "gestor", "admin"}
    assert set(components["StatusInput"]["properties"]["status"]["enum"]) == {"active", "suspended"}


def test_the_account_models_carry_nothing_financial(schema: dict[str, Any]) -> None:
    """D3: el administrador no ve ningún dato financiero; ni el modelo de la cuenta ni el de la actividad pueden tener un campo así."""
    components = schema["components"]["schemas"]
    forbidden = ("iban", "tax_id", "nif", "invoice", "expense", "amount", "total", "cents", "legal_name", "fiscal")
    for name in ("Account", "AccountPage", "AccountActivityEntry", "AccountActivityPage"):
        for field in components[name]["properties"]:
            assert not any(word in field for word in forbidden), f"{name}.{field}"


def test_the_agent_is_never_part_of_the_published_contract(schema: dict[str, Any]) -> None:
    """La sincronización con el agente es interna: la API solo publica su estado, no el contrato C4 ni sus campos."""
    text = str(schema["paths"]).lower() + str(schema["components"]["schemas"]).lower()
    assert "x-user-token" not in text and "agents_api_key" not in text
