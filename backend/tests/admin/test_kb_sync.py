"""SPEC-W-015 AC-19 a AC-21 y D-14 · La sincronización de la base de conocimiento con el agente al publicar, retirar y reintentar.

Se prueba contra el agente simulado de siempre y contra uno controlable por callback (`CallbackAgent`): un 409, una publicación concurrente, un fallo
inesperado y la comprobación de que **no se retiene ninguna conexión de la base de datos** mientras se llama al agente.
"""

from typing import Any

import pytest
from psycopg_pool import ConnectionPool

from cuadre.agents import AgentsError, FailureCode, FakeAgentsClient
from cuadre_contracts import KnowledgeAck, KnowledgeSnapshot
from tests.admin.conftest import Api, CallbackAgent
from tests.support import call

PUBLISH = "/api/admin/knowledge/{}/publish"
RETIRE = "/api/admin/knowledge/{}/retire"
STALE = AgentsError(FailureCode.agents_unavailable, http_status=409)


def stale() -> AgentsError:
    return AgentsError(FailureCode.agents_unavailable, http_status=409)


def settle(api: Api) -> dict[str, Any]:
    """Deja la sincronización al día con el agente de siempre: cada prueba parte de «nada pendiente»."""
    api.use_agent(FakeAgentsClient())
    response = api.admin("POST", "/api/admin/knowledge-sync")
    assert response.status_code == 200 and response.json()["status"] == "synced", response.text
    state: dict[str, Any] = response.json()
    return state


# --- AC-19 · lo que recibe el agente --------------------------------------------------------------------------------------------


def test_publishing_sends_the_whole_published_snapshot_with_the_new_revision(api: Api) -> None:
    settle(api)
    first, second = api.create_doc(), api.create_doc()
    api.publish(first["id"])
    result = api.publish(second["id"])

    snapshot = api.agents.last_knowledge
    assert snapshot is not None and snapshot.revision == result["sync"]["revision"]
    assert {str(d.id) for d in snapshot.documents} == {first["document_key"], second["document_key"]}, (
        "reemplazo total: todo lo publicado"
    )
    sent = {str(d.id): d for d in snapshot.documents}[second["document_key"]]
    assert (sent.version, sent.kind.value, sent.title, sent.body) == (1, "app_help", second["title"], second["body"])
    assert (result["sync"]["status"], result["sync"]["last_error_code"], result["sync"]["synced_revision"]) == (
        "synced",
        None,
        snapshot.revision,
    )
    assert result["sync"]["synced_at"] is not None


def test_only_published_documents_are_sent_never_drafts_nor_retired_ones(api: Api) -> None:
    settle(api)
    published, retired = api.create_doc(), api.create_doc()
    draft = api.create_doc()
    api.publish(published["id"])
    api.publish(retired["id"])
    api.admin("POST", RETIRE.format(retired["id"]))
    api.publish(api.create_doc()["id"])  # otra publicación: así hay una última instantánea que mirar

    snapshot = api.agents.last_knowledge
    assert snapshot is not None
    keys = {str(d.id) for d in snapshot.documents}
    assert published["document_key"] in keys
    assert retired["document_key"] not in keys and draft["document_key"] not in keys


def test_retiring_the_last_document_sends_an_empty_snapshot_that_empties_the_agent(api: Api) -> None:
    settle(api)
    document = api.create_doc()
    api.publish(document["id"])
    result = api.admin("POST", RETIRE.format(document["id"])).json()
    snapshot = api.agents.last_knowledge
    assert snapshot is not None and snapshot.documents == [] and snapshot.revision == result["sync"]["revision"]
    assert result["sync"]["status"] == "synced"


def test_the_request_id_of_the_request_travels_to_the_agent(api: Api) -> None:
    settle(api)
    agent = api.use_agent(CallbackAgent(lambda snapshot, n: None))
    document = api.create_doc()
    response = api.admin("POST", PUBLISH.format(document["id"]))
    assert isinstance(agent, CallbackAgent) and agent.request_ids == [response.headers["x-request-id"]]


# --- AC-20 · el agente falla: la publicación se mantiene -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("script", "code"),
    [
        (AgentsError(FailureCode.upstream_error, http_status=502), "agents_unavailable"),
        (AgentsError(FailureCode.timeout), "agents_unavailable"),
        (AgentsError(FailureCode.agents_unavailable), "agents_unavailable"),
        (AgentsError(FailureCode.agents_unavailable, http_status=401), "agents_unavailable"),
        (AgentsError(FailureCode.internal, http_status=400), "agents_rejected"),
        (AgentsError(FailureCode.internal, http_status=422), "agents_rejected"),
        (AgentsError(FailureCode.payload_too_large, http_status=413), "agents_rejected"),
        (AgentsError(FailureCode.invalid_response, http_status=200), "agents_invalid_response"),
        (KnowledgeAck(revision=0, documents=999), "agents_invalid_response"),  # una respuesta que no repite lo enviado
    ],
    ids=lambda v: v if isinstance(v, str) else None,
)
def test_a_failure_of_the_agent_keeps_the_publication_and_leaves_it_pending(api: Api, script: Any, code: str) -> None:
    settle(api)
    api.use_agent(FakeAgentsClient(knowledge_script=[script]))
    draft = api.create_doc()
    response = api.admin("POST", PUBLISH.format(draft["id"]))
    assert response.status_code == 200, "un fallo del agente no es un error HTTP"
    result = response.json()
    assert result["document"]["status"] == "published"
    assert (result["sync"]["status"], result["sync"]["last_error_code"]) == ("pending", code)
    assert result["sync"]["synced_revision"] < result["sync"]["revision"]
    assert api.sync_state() == result["sync"]
    assert api.admin("GET", f"/api/admin/knowledge/{draft['id']}").json()["status"] == "published"


def test_retiring_also_survives_a_failure_of_the_agent(api: Api) -> None:
    settle(api)
    document = api.create_doc()
    api.publish(document["id"])
    api.use_agent(FakeAgentsClient(knowledge_script=[AgentsError(FailureCode.upstream_error, http_status=502)]))
    result = api.admin("POST", RETIRE.format(document["id"])).json()
    assert (result["document"]["status"], result["sync"]["status"], result["sync"]["last_error_code"]) == (
        "retired",
        "pending",
        "agents_unavailable",
    )


# --- AC-21 · reintentar -------------------------------------------------------------------------------------------------------


def test_retrying_after_the_agent_recovers_clears_the_error_and_is_idempotent(api: Api) -> None:
    settle(api)
    api.use_agent(FakeAgentsClient(knowledge_script=[AgentsError(FailureCode.upstream_error, http_status=502)]))
    document = api.create_doc()
    failed = api.admin("POST", PUBLISH.format(document["id"])).json()["sync"]
    assert failed["status"] == "pending"

    recovered = api.use_agent(FakeAgentsClient())
    first = api.admin("POST", "/api/admin/knowledge-sync")
    assert first.status_code == 200 and first.headers["cache-control"] == "private, no-store"
    state = first.json()
    assert (state["status"], state["last_error_code"], state["synced_revision"]) == ("synced", None, failed["revision"])
    assert len(recovered.knowledge_calls) == 1

    again = api.admin("POST", "/api/admin/knowledge-sync").json()
    assert again == state and len(recovered.knowledge_calls) == 1, "con nada pendiente no se llama al agente"


def test_a_retry_that_fails_again_keeps_the_new_error(api: Api) -> None:
    settle(api)
    api.use_agent(FakeAgentsClient(knowledge_script=[AgentsError(FailureCode.upstream_error, http_status=502)]))
    api.admin("POST", PUBLISH.format(api.create_doc()["id"]))
    api.use_agent(FakeAgentsClient(knowledge_script=[AgentsError(FailureCode.internal, http_status=400)]))
    state = api.admin("POST", "/api/admin/knowledge-sync").json()
    assert (state["status"], state["last_error_code"]) == ("pending", "agents_rejected")


def test_nothing_pending_means_the_agent_is_not_called(api: Api) -> None:
    settle(api)
    agent = api.use_agent(CallbackAgent(lambda snapshot, n: None))
    assert api.admin("POST", "/api/admin/knowledge-sync").json()["status"] == "synced"
    assert isinstance(agent, CallbackAgent) and agent.sync_calls == 0


# --- D-11 y D-14 · revisión atrasada --------------------------------------------------------------------------------------------


def test_a_409_is_not_an_error_the_snapshot_is_read_again_and_sent_once_more(api: Api) -> None:
    settle(api)

    def handler(snapshot: KnowledgeSnapshot, n: int) -> KnowledgeAck | None:
        if n == 1:
            raise stale()
        return None

    agent = api.use_agent(CallbackAgent(handler))
    result = api.admin("POST", PUBLISH.format(api.create_doc()["id"])).json()
    assert isinstance(agent, CallbackAgent) and agent.sync_calls == 2
    assert (result["sync"]["status"], result["sync"]["last_error_code"]) == ("synced", None)


def test_two_409_in_a_row_leave_it_pending_without_an_error_and_without_a_third_try(api: Api) -> None:
    settle(api)

    def handler(snapshot: KnowledgeSnapshot, n: int) -> KnowledgeAck | None:
        raise stale()

    agent = api.use_agent(CallbackAgent(handler))
    result = api.admin("POST", PUBLISH.format(api.create_doc()["id"])).json()
    assert isinstance(agent, CallbackAgent) and agent.sync_calls == 2
    assert result["document"]["status"] == "published"
    assert (result["sync"]["status"], result["sync"]["last_error_code"]) == ("pending", None), (
        "superada por otra: no es un fallo"
    )


def test_a_revision_that_rises_while_sending_only_marks_the_one_that_was_sent(
    api: Api, app_pool: ConnectionPool[Any]
) -> None:
    settle(api)
    second = api.create_doc()

    def handler(snapshot: KnowledgeSnapshot, n: int) -> KnowledgeAck | None:
        if n == 1:  # mientras «el agente trabaja», otra publicación confirma una revisión más
            assert not call(app_pool, api.cast.adan, "kb_publish", second["id"]).error
        return None

    agent = api.use_agent(CallbackAgent(handler))
    sent = api.admin("POST", PUBLISH.format(api.create_doc()["id"])).json()["sync"]
    assert isinstance(agent, CallbackAgent) and agent.sync_calls == 1
    assert sent["status"] == "pending" and sent["last_error_code"] is None
    assert sent["synced_revision"] == sent["revision"] - 1, "solo se marcó la revisión enviada"

    caught_up = api.admin("POST", "/api/admin/knowledge-sync").json()
    assert caught_up["status"] == "synced" and agent.sync_calls == 2
    assert {str(d.id) for d in agent.knowledge_calls[-1].documents} >= {second["document_key"]}


# --- D-14 · la conexión no se retiene durante la llamada al agente ----------------------------------------------------------------


def test_no_database_connection_is_held_while_the_agent_is_called(api: Api) -> None:
    settle(api)
    pool = api.app.state.db_pool
    in_use: list[int] = []

    def handler(snapshot: KnowledgeSnapshot, n: int) -> KnowledgeAck | None:
        stats = pool.get_stats()
        in_use.append(stats["pool_size"] - stats["pool_available"])
        return None

    api.use_agent(CallbackAgent(handler))
    api.admin("POST", PUBLISH.format(api.create_doc()["id"]))
    assert in_use == [0], f"conexiones en uso durante la llamada al agente: {in_use}"


# --- Lo inesperado --------------------------------------------------------------------------------------------------------------


def test_an_unexpected_failure_of_the_agent_client_is_a_500_but_the_publication_stays(api: Api) -> None:
    settle(api)

    def handler(snapshot: KnowledgeSnapshot, n: int) -> KnowledgeAck | None:
        raise RuntimeError("fallo inesperado del cliente")

    api.use_agent(CallbackAgent(handler))
    draft = api.create_doc()
    response = api.admin("POST", PUBLISH.format(draft["id"]))
    assert response.status_code == 500 and response.headers["content-type"].startswith("application/problem+json")
    assert "fallo inesperado del cliente" not in response.text, "el detalle del fallo no sale de la API"
    assert api.admin("GET", f"/api/admin/knowledge/{draft['id']}").json()["status"] == "published"
    assert api.sync_state()["status"] == "pending"
