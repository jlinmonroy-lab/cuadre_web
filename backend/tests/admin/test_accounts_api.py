"""SPEC-W-015 AC-01 a AC-10 · Cuentas y roles por la API: listado con filtros y cursor, cambio de rol, suspensión y registro de actividad."""

from typing import Any

import pytest
from psycopg import Connection
from psycopg.rows import DictRow

from tests.admin.conftest import Api, account_suffix
from tests.support import make_cast

ACCOUNT_FIELDS = {"id", "email", "display_name", "role", "status", "created_at"}


def found(api: Api, **params: Any) -> list[dict[str, Any]]:
    response = api.admin("GET", "/api/admin/accounts", params=params)
    assert response.status_code == 200, response.text
    items: list[dict[str, Any]] = response.json()["items"]
    return items


def mine(api: Api, **params: Any) -> list[dict[str, Any]]:
    """Las cuentas de este test (las cinco del reparto comparten un trozo del correo)."""
    return found(api, q=account_suffix(api.cast.alicia), **params)


# --- AC-01 · listado ------------------------------------------------------------------------------------------------------------


def test_the_list_has_only_account_metadata_newest_first(api: Api) -> None:
    response = api.admin("GET", "/api/admin/accounts", params={"q": account_suffix(api.cast.alicia)})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    items = response.json()["items"]
    assert {item["email"] for item in items} == {p.email for p in api.cast.everyone()}
    assert all(set(item) == ACCOUNT_FIELDS for item in items), "ni un dato financiero ni nada más que los metadatos"
    roles = {item["email"]: item["role"] for item in items}
    assert roles[api.cast.alicia.email] == "usuario" and roles[api.cast.gina.email] == "gestor"
    assert roles[api.cast.adan.email] == "admin"
    created = [item["created_at"] for item in items]
    assert created == sorted(created, reverse=True)


def test_the_filters_by_role_and_status_combine(api: Api, admin: Connection[DictRow]) -> None:
    admin.execute("update public.profiles set status = 'suspended' where id = %s", (api.cast.gus.id,))
    assert {i["email"] for i in mine(api, role="gestor")} == {api.cast.gina.email, api.cast.gus.email}
    assert {i["email"] for i in mine(api, status="suspended")} == {api.cast.gus.email}
    assert {i["email"] for i in mine(api, role="gestor", status="active")} == {api.cast.gina.email}
    assert {i["email"] for i in mine(api, role="admin", status="suspended")} == set()


def test_the_search_is_case_insensitive_and_by_a_piece_of_the_email(api: Api) -> None:
    suffix = account_suffix(api.cast.alicia)
    assert {i["email"] for i in found(api, q=f"ALICIA.{suffix.upper()}")} == {api.cast.alicia.email}
    assert {i["email"] for i in found(api, q=f"  alicia.{suffix}  ")} == {api.cast.alicia.email}, (
        "se ignoran los espacios de los extremos"
    )


def test_the_cursor_walks_the_whole_list_without_repeating_or_skipping(api: Api, admin: Connection[DictRow]) -> None:
    for _ in range(
        21
    ):  # con las cinco de este test y las del seed hay más de 100 cuentas aunque la base esté recién creada: dos páginas llenas y una más
        make_cast(admin)
    seen: list[dict[str, Any]] = []
    cursor: str | None = None
    for page in range(3):
        params = {"q": "@example.test", **({"cursor": cursor} if cursor else {})}
        body = api.admin("GET", "/api/admin/accounts", params=params).json()
        if page < 2:
            assert len(body["items"]) == 50, f"la página {page + 1} debería estar llena"
        else:
            assert len(body["items"]) >= 1
        seen += body["items"]
        cursor = body["next_cursor"]
        if page < 2:
            assert cursor is not None
    ids = [item["id"] for item in seen]
    assert len(ids) == len(set(ids)), "ninguna cuenta se repite entre páginas"
    keys = [(item["created_at"], item["id"]) for item in seen]
    assert keys == sorted(keys, reverse=True), "el orden es estable de una página a otra"


def test_the_last_page_has_no_cursor(api: Api) -> None:
    body = api.admin("GET", "/api/admin/accounts", params={"q": account_suffix(api.cast.alicia)}).json()
    assert len(body["items"]) == 5 and body["next_cursor"] is None


# --- AC-02 · la búsqueda es literal ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("query", ["%", "_", "\\", "%%", "a%b", "'; drop table profiles; --", '"', "ñ%"])
def test_special_characters_in_the_search_are_literal_and_never_widen_it(api: Api, query: str) -> None:
    """Sin escapar, `%` devolvería todas las cuentas y `_` cualquier correo de una sola letra."""
    assert found(api, q=query) == []
    assert api.admin("GET", "/api/admin/accounts", params={"q": query}).status_code == 200


def test_an_empty_search_is_no_search(api: Api) -> None:
    assert len(found(api, q="   ")) == 50


# --- Parámetros no válidos ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("params", [{"role": "root"}, {"status": "deleted"}, {"q": "x" * 101}, {"cursor": "x" * 201}])
def test_a_wrong_parameter_is_a_422(api: Api, params: dict[str, str]) -> None:
    response = api.admin("GET", "/api/admin/accounts", params=params)
    assert response.status_code == 422 and response.json()["code"] == "validation_error"


@pytest.mark.parametrize("cursor", ["no es un cursor", "e30", "abc-def_ghi", "e1wiY1wiOjF9"])
def test_a_malformed_cursor_is_invalid_cursor(api: Api, cursor: str) -> None:
    response = api.admin("GET", "/api/admin/accounts", params={"cursor": cursor})
    assert (response.status_code, response.json()["code"]) == (422, "invalid_cursor")


# --- AC-04 · solo un administrador activo ---------------------------------------------------------------------------------------

ROUTES = [
    ("GET", "/api/admin/accounts"),
    ("POST", "/api/admin/accounts/00000000-0000-4000-8000-000000000001/role"),
    ("GET", "/api/admin/activity"),
    ("GET", "/api/admin/knowledge"),
    ("POST", "/api/admin/knowledge"),
    ("GET", "/api/admin/knowledge-sync"),
    ("POST", "/api/admin/knowledge-sync"),
]


@pytest.mark.parametrize(("method", "url"), ROUTES)
@pytest.mark.parametrize("who", ["alicia", "gina"])
def test_a_user_or_a_gestor_gets_403_forbidden(api: Api, method: str, url: str, who: str) -> None:
    response = api.request(method, url, getattr(api.cast, who), json={"role": "usuario"})
    assert (response.status_code, response.json()["code"]) == (403, "forbidden")
    assert response.headers["content-type"].startswith("application/problem+json")


@pytest.mark.parametrize(("method", "url"), ROUTES)
def test_without_a_session_it_is_401(api: Api, method: str, url: str) -> None:
    response = api.request(method, url, None, json={"role": "usuario"})
    assert (response.status_code, response.json()["code"]) == (401, "unauthenticated")


@pytest.mark.parametrize(("method", "url"), ROUTES)
def test_a_suspended_admin_gets_403_account_suspended(
    api: Api, admin: Connection[DictRow], method: str, url: str
) -> None:
    admin.execute("update public.profiles set status = 'suspended' where id = %s", (api.cast.adan.id,))
    response = api.admin(method, url, json={"role": "usuario"})
    assert (response.status_code, response.json()["code"]) == (403, "account_suspended")


# --- AC-05 a AC-09 · cambiar rol y estado ---------------------------------------------------------------------------------------


def test_changing_a_role_is_logged_and_takes_effect_on_the_next_request(api: Api, admin: Connection[DictRow]) -> None:
    beto = api.cast.beto
    assert api.request("GET", "/api/gestor/invitaciones", beto).status_code == 403, (
        "un usuario no entra en lo del gestor"
    )

    response = api.admin("POST", f"/api/admin/accounts/{beto.id}/role", json={"role": "gestor"})
    assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
    account = response.json()
    assert set(account) == ACCOUNT_FIELDS and (account["id"], account["role"], account["status"]) == (
        str(beto.id),
        "gestor",
        "active",
    )

    assert api.request("GET", "/api/gestor/invitaciones", beto).status_code == 200, "rige en su siguiente petición"
    entry = admin.execute(
        "select actor_id, actor_role, metadata from public.activity_log where owner_id = %s and action = 'account.role_changed'",
        (beto.id,),
    ).fetchone()
    assert entry is not None and (entry["actor_id"], entry["actor_role"]) == (api.cast.adan.id, "admin")
    assert entry["metadata"] == {"from": "usuario", "to": "gestor"}


def test_demoting_a_gestor_closes_their_access_on_the_next_request(api: Api) -> None:
    gina, alicia = api.cast.gina, api.cast.alicia
    invited = api.request("POST", "/api/gestor/accesos", alicia, json={"email": gina.email})
    assert invited.status_code == 201
    assert api.request("POST", f"/api/gestor/invitaciones/{invited.json()['id']}/aceptar", gina).status_code in (
        200,
        204,
    )
    assert api.request("GET", "/api/gestor/cartera", gina).status_code == 200

    assert api.admin("POST", f"/api/admin/accounts/{gina.id}/role", json={"role": "usuario"}).status_code == 200
    denied = api.request("GET", "/api/gestor/cartera", gina)
    assert (denied.status_code, denied.json()["code"]) == (403, "forbidden")


def test_suspending_and_reactivating_an_account(api: Api) -> None:
    beto = api.cast.beto
    assert api.request("GET", "/api/me", beto).status_code == 200
    suspended = api.admin("POST", f"/api/admin/accounts/{beto.id}/status", json={"status": "suspended"})
    assert suspended.status_code == 200 and suspended.json()["status"] == "suspended"
    denied = api.request("GET", "/api/me", beto)
    assert (denied.status_code, denied.json()["code"]) == (403, "account_suspended")

    assert (
        api.admin("POST", f"/api/admin/accounts/{beto.id}/status", json={"status": "active"}).json()["status"]
        == "active"
    )
    assert api.request("GET", "/api/me", beto).status_code == 200


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("role", {"role": "usuario"}),
        ("role", {"role": "admin"}),
        ("status", {"status": "suspended"}),
        ("status", {"status": "active"}),
    ],
)
def test_an_admin_cannot_modify_their_own_account(
    api: Api, admin: Connection[DictRow], path: str, body: dict[str, str]
) -> None:
    response = api.admin("POST", f"/api/admin/accounts/{api.cast.adan.id}/{path}", json=body)
    assert (response.status_code, response.json()["code"]) == (409, "cannot_modify_self")
    row = admin.execute("select role, status from public.profiles where id = %s", (api.cast.adan.id,)).fetchone()
    assert row == {"role": "admin", "status": "active"}


@pytest.mark.parametrize("path, body", [("role", {"role": "gestor"}), ("status", {"status": "suspended"})])
def test_an_unknown_account_is_404(api: Api, path: str, body: dict[str, str]) -> None:
    response = api.admin("POST", f"/api/admin/accounts/00000000-0000-4000-8000-0000000000aa/{path}", json=body)
    assert (response.status_code, response.json()["code"]) == (404, "target_not_found")


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("role", {"role": "root"}),
        ("role", {}),
        ("status", {"status": "deleted"}),
        ("role", {"role": None}),
        ("status", {"role": "gestor"}),
    ],
)
def test_a_wrong_value_is_a_422_and_changes_nothing(
    api: Api, admin: Connection[DictRow], path: str, body: dict[str, Any]
) -> None:
    response = api.admin("POST", f"/api/admin/accounts/{api.cast.beto.id}/{path}", json=body)
    assert (response.status_code, response.json()["code"]) == (422, "validation_error")
    row = admin.execute("select role, status from public.profiles where id = %s", (api.cast.beto.id,)).fetchone()
    assert row == {"role": "usuario", "status": "active"}


def test_a_malformed_account_id_is_a_422(api: Api) -> None:
    response = api.admin("POST", "/api/admin/accounts/no-es-uuid/role", json={"role": "gestor"})
    assert (response.status_code, response.json()["code"]) == (422, "validation_error")


# --- AC-10 · dos administradores -----------------------------------------------------------------------------------------------


def test_an_admin_who_was_demoted_gets_403_on_the_very_next_request(api: Api) -> None:
    """Quien pierde el rol (por ejemplo, ante otro administrador que lo degrada a la vez) recibe 403: el rol sale de la base en cada petición."""
    adan, beto = api.cast.adan, api.cast.beto
    assert api.admin("POST", f"/api/admin/accounts/{beto.id}/role", json={"role": "admin"}).status_code == 200
    demoted = api.request("POST", f"/api/admin/accounts/{adan.id}/role", beto, json={"role": "usuario"})
    assert demoted.status_code == 200 and demoted.json()["role"] == "usuario"

    denied = api.admin("POST", f"/api/admin/accounts/{beto.id}/role", json={"role": "usuario"})
    assert (denied.status_code, denied.json()["code"]) == (403, "forbidden")
    assert api.request("GET", "/api/admin/accounts", beto).status_code == 200, "el ganador sigue siendo administrador"


# --- Actividad ------------------------------------------------------------------------------------------------------------------


def test_the_activity_lists_account_events_with_who_did_what(api: Api) -> None:
    beto = api.cast.beto
    api.admin("POST", f"/api/admin/accounts/{beto.id}/role", json={"role": "gestor"})
    api.admin("POST", f"/api/admin/accounts/{beto.id}/status", json={"status": "suspended"})
    response = api.admin("GET", "/api/admin/activity")
    assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
    items = response.json()["items"]
    changes = [i for i in items if i["target_email"] == beto.email]
    assert [i["action"] for i in changes[:2]] == ["account.status_changed", "account.role_changed"], (
        "el más reciente primero"
    )
    status_change, role_change = changes[:2]
    assert role_change["metadata"] == {"from": "usuario", "to": "gestor"}
    assert status_change["metadata"] == {"from": "active", "to": "suspended"}
    for change in (role_change, status_change):
        assert (change["actor_email"], change["actor_role"]) == (api.cast.adan.email, "admin")
        assert set(change) == {
            "id",
            "occurred_at",
            "action",
            "actor_email",
            "actor_role",
            "target_email",
            "entity_type",
            "entity_id",
            "metadata",
        }
    ids = [i["id"] for i in items]
    assert ids == sorted(ids, reverse=True)


def test_the_activity_cursor_walks_pages_of_fifty(api: Api, admin: Connection[DictRow]) -> None:
    for _ in range(
        21
    ):  # cada alta de cuenta deja su evento `account.created`: más de 100 aunque la base esté recién creada
        make_cast(admin)
    first = api.admin("GET", "/api/admin/activity").json()
    assert len(first["items"]) == 50 and first["next_cursor"] is not None
    second = api.admin("GET", "/api/admin/activity", params={"cursor": first["next_cursor"]}).json()
    assert len(second["items"]) == 50
    assert {i["id"] for i in first["items"]}.isdisjoint({i["id"] for i in second["items"]})
    assert min(i["id"] for i in first["items"]) > max(i["id"] for i in second["items"])


@pytest.mark.parametrize("cursor", ["abc", "-5", "1.5", "9" * 19, " 7", "7 "])
def test_a_malformed_activity_cursor_is_invalid_cursor(api: Api, cursor: str) -> None:
    response = api.admin("GET", "/api/admin/activity", params={"cursor": cursor})
    assert (response.status_code, response.json()["code"]) == (422, "invalid_cursor")


def test_the_activity_shows_only_the_account_category(api: Api, admin: Connection[DictRow]) -> None:
    """Un evento de otra categoría (acceso del gestor, datos) no lo ve el administrador, ni por la API ni por la base (D3)."""
    api.request("POST", "/api/gestor/accesos", api.cast.alicia, json={"email": api.cast.gina.email})
    actions = {i["action"] for i in api.admin("GET", "/api/admin/activity").json()["items"]}
    assert actions and all(a.startswith(("account.", "kb.")) for a in actions)
    assert not any(a.startswith(("gestor_access.", "gestor.", "document.", "expense.", "invoice.")) for a in actions)
    total = admin.execute("select count(*) as n from public.activity_log where category <> 'account'").fetchone()
    assert total is not None and total["n"] > 0, "la base sí tiene eventos de otras categorías: la API no los enseña"

    # Un evento de otra categoría cuyo dueño es el propio administrador sí lo permite la RLS (las filas propias): el filtro de la consulta es el que lo oculta.
    admin.execute(
        "insert into public.activity_log (category, actor_id, actor_role, owner_id, action, entity_type, entity_id) "
        "values ('data', %s, 'admin', %s, 'document.uploaded', 'document', 'marca-de-prueba')",
        (api.cast.adan.id, api.cast.adan.id),
    )
    own = api.admin("GET", "/api/admin/activity").json()["items"]
    assert "marca-de-prueba" not in {i["entity_id"] for i in own}
