"""SPEC-W-015 AC-22 y D-08 · La auditoría y los registros de la base de conocimiento no llevan nunca el contenido de un documento.

Ni el título, ni el texto, ni el organismo, ni la URL llegan a `activity_log`, a la respuesta de la actividad ni a ningún registro de la aplicación, ni en los éxitos
ni en los fallos (un documento no válido, un agente caído o un fallo inesperado).
"""

from typing import Any

from psycopg import Connection
from psycopg.rows import DictRow
from psycopg_pool import ConnectionPool

from cuadre.agents import AgentsError, FailureCode, FakeAgentsClient
from tests.admin.conftest import Api, official_doc
from tests.agents.support import captured_logs, rendered
from tests.support import attempt

RESERVED = "xyz-reservado"
CONTENT_WORDS = [RESERVED, "reservado.example", "Organismo reservado"]


def secret_doc(**over: Any) -> dict[str, Any]:
    secrets = {
        "title": f"Título {RESERVED}",
        "publisher": f"Organismo reservado {RESERVED}",
        "url": f"https://reservado.example/{RESERVED}",
        "body": f"Cuerpo del documento {RESERVED}",
    }
    return official_doc(**{**secrets, **over})


def test_every_action_is_audited_without_any_content_and_nothing_reaches_the_logs(
    api: Api, admin: Connection[DictRow], app_pool: ConnectionPool[Any]
) -> None:
    api.use_agent(FakeAgentsClient())
    api.admin("POST", "/api/admin/knowledge-sync")  # nada pendiente de antes
    responses = []
    with captured_logs("cuadre") as records:
        created = api.admin("POST", "/api/admin/knowledge", json=secret_doc())
        document = created.json()
        responses.append(created)
        responses.append(
            api.admin("PUT", f"/api/admin/knowledge/{document['id']}", json=secret_doc(body=f"Otro cuerpo {RESERVED}"))
        )
        responses.append(
            api.admin("POST", "/api/admin/knowledge", json=secret_doc(publisher=None, valid_as_of="2099-01-01"))
        )  # no válido
        api.use_agent(FakeAgentsClient(knowledge_script=[AgentsError(FailureCode.upstream_error, http_status=502)]))
        responses.append(api.admin("POST", f"/api/admin/knowledge/{document['id']}/publish"))  # el agente falla
        api.use_agent(FakeAgentsClient())
        responses.append(api.admin("POST", "/api/admin/knowledge-sync"))
        version = api.admin("POST", f"/api/admin/knowledge/{document['id']}/new-version")
        responses.append(version)
        responses.append(api.admin("POST", f"/api/admin/knowledge/{version.json()['id']}/discard"))
        responses.append(api.admin("POST", f"/api/admin/knowledge/{document['id']}/retire"))
        activity = api.admin("GET", "/api/admin/activity", params={})
    # crear, guardar, un documento no válido, publicar con el agente caído, reintentar, nueva versión, descartarla y retirar
    assert [r.status_code for r in responses] == [201, 200, 422, 200, 200, 201, 204, 200]
    assert activity.status_code == 200

    text = rendered(records)
    assert records, "la aplicación debe registrar lo que hace"
    for word in CONTENT_WORDS:
        assert word not in text, f"el registro contiene {word!r}"

    rows = admin.execute(
        "select action, category, actor_role, owner_id, entity_type, metadata from public.activity_log where entity_id = any(%s) order by id",
        ([document["id"], version.json()["id"]],),
    ).fetchall()
    assert [r["action"] for r in rows] == [
        "kb.document_saved",  # crear
        "kb.document_saved",  # guardar
        "kb.document_published",
        "kb.document_saved",  # nueva versión
        "kb.document_discarded",
        "kb.document_retired",
    ]
    for row in rows:
        assert (row["category"], row["actor_role"], row["owner_id"], row["entity_type"]) == (
            "account",
            "admin",
            None,
            "kb_document",
        )
        assert set(row["metadata"]) == {"document_key", "version", "kind"}
        assert not any(word in str(row["metadata"]) for word in CONTENT_WORDS)

    synced = admin.execute(
        "select metadata from public.activity_log where action = 'kb.synced' order by id desc limit 3"
    ).fetchall()
    assert synced and all(set(r["metadata"]) == {"revision", "ok", "error_code"} for r in synced)

    for word in CONTENT_WORDS:
        assert word not in activity.text, "la respuesta de la actividad no lleva contenido"
    shown = {i["action"] for i in activity.json()["items"]}
    assert {
        "kb.document_saved",
        "kb.document_published",
        "kb.document_retired",
        "kb.document_discarded",
        "kb.synced",
    } <= shown


def test_a_failed_validation_logs_the_code_but_never_the_text_that_was_sent(api: Api) -> None:
    with captured_logs("cuadre") as records:
        response = api.admin("POST", "/api/admin/knowledge", json=secret_doc(publisher=None))
    assert response.status_code == 422
    for word in CONTENT_WORDS:
        assert word not in rendered(records) and word not in response.text


def test_a_failed_sync_logs_only_codes_and_the_revision(api: Api) -> None:
    api.use_agent(FakeAgentsClient())
    api.admin("POST", "/api/admin/knowledge-sync")
    api.use_agent(FakeAgentsClient(knowledge_script=[AgentsError(FailureCode.internal, http_status=400)]))
    document = api.create_doc(**secret_doc())
    with captured_logs("cuadre.admin") as records:
        api.admin("POST", f"/api/admin/knowledge/{document['id']}/publish")
    (record,) = [r for r in records if r.getMessage() == "kb_sync_failed"]
    assert (record.outcome, record.status) == ("agents_rejected", 400) and isinstance(record.revision, int)
    for word in CONTENT_WORDS:
        assert word not in rendered(records)


def test_users_and_gestors_read_none_of_the_audit_of_the_knowledge_base(api: Api, admin: Connection[DictRow]) -> None:
    api.create_doc()
    total = admin.execute("select count(*) as n from public.activity_log where action like 'kb.%%'").fetchone()
    assert total is not None and total["n"] > 0
    pool = api.app.state.db_pool
    for person in (api.cast.alicia, api.cast.gina, api.cast.gus):
        out = attempt(pool, person, "select count(*) as n from public.activity_log where action like 'kb.%%'")
        assert not out.error and out.rows[0]["n"] == 0, person.key
