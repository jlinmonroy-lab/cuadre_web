"""C4 · Base de conocimiento: `sync_knowledge` en el cliente HTTP y en el simulado (SPEC-W-015 AC-19 a AC-21 y AC-24, ADR-0017).

Como en C1, tiempos, conexiones rechazadas, reintentos y cabeceras se prueban de verdad por el cable contra un servidor local guionado.
El texto, los títulos y las URLs de los documentos nunca pueden llegar a un registro ni a una excepción.
"""

import contextlib
import json
import time
import uuid
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from cuadre.agents import (
    AgentsClient,
    AgentsError,
    FailureCode,
    FakeAgentsClient,
    HttpAgentsClient,
    check_ack,
    get_agents_client,
    is_stale_revision,
    sync_error_code,
)
from cuadre.agents import http as http_module
from cuadre.agents.fake import MAX_RECORDED_CALLS, FakeScriptExhausted
from cuadre_contracts import KnowledgeAck, KnowledgeDocument, KnowledgeKind, KnowledgeSnapshot
from tests.agents.server import Reply, ScriptedServer, closed_port_url
from tests.agents.support import (
    API_KEY,
    KNOWLEDGE_EXAMPLES,
    SCHEMAS,
    captured_logs,
    knowledge_json,
    knowledge_snapshot,
    make_settings,
    rendered,
)

RID = "req-0000002"
SNAPSHOT = knowledge_snapshot("snapshot")
EMPTY = knowledge_snapshot("snapshot_empty")
OK = knowledge_json("snapshot.response.json")


def error_body(code: str = "invalid_request") -> dict[str, str]:
    return {"code": code, "message": "texto del agente que no debe llegar a nadie", "trace_id": "trc_err_1"}


def client(server: ScriptedServer, sleeps: list[int] | None = None, **kwargs: Any) -> HttpAgentsClient:
    sleeps = [] if sleeps is None else sleeps
    return HttpAgentsClient(server.url, API_KEY, sleep=sleeps.append, **kwargs)


def sync(c: AgentsClient, snapshot: KnowledgeSnapshot = SNAPSHOT) -> KnowledgeAck:
    return c.sync_knowledge(snapshot, request_id=RID)


def failure(c: AgentsClient, snapshot: KnowledgeSnapshot = SNAPSHOT) -> AgentsError:
    with pytest.raises(AgentsError) as caught:
        sync(c, snapshot)
    return caught.value


def many_documents(count: int) -> KnowledgeSnapshot:
    documents = [
        KnowledgeDocument(id=uuid.uuid4(), version=1, kind=KnowledgeKind.app_help, title=f"Documento {n}", body="Texto")
        for n in range(count)
    ]
    return KnowledgeSnapshot(revision=count, documents=documents)


# --- El contrato (modelos y esquemas) ------------------------------------------------------------------------------------------


def valid_document(**changes: Any) -> dict[str, Any]:
    return {"id": str(uuid.uuid4()), "version": 1, "kind": "app_help", "title": "T", "body": "B", **changes}


@pytest.mark.parametrize(
    "document",
    [
        pytest.param(valid_document(version=0), id="versión 0"),
        pytest.param(valid_document(kind="otra"), id="tipo desconocido"),
        pytest.param(valid_document(title=""), id="título vacío"),
        pytest.param(valid_document(title="x" * 201), id="título de 201"),
        pytest.param(valid_document(body=""), id="texto vacío"),
        pytest.param(valid_document(body="x" * 50_001), id="texto de 50.001"),
        pytest.param(valid_document(publisher="x" * 121), id="organismo de 121"),
        pytest.param(valid_document(url="no es una url"), id="URL no válida"),
        pytest.param(valid_document(valid_as_of="01/02/2026"), id="fecha no ISO"),
        pytest.param(valid_document(id="no-es-uuid"), id="id no uuid"),
    ],
)
def test_the_contract_models_enforce_the_documented_bounds(document: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        KnowledgeSnapshot.model_validate({"revision": 1, "documents": [document]})


def test_the_contract_bounds_of_the_snapshot_and_the_ack() -> None:
    assert len(many_documents(200).documents) == 200
    with pytest.raises(ValidationError):
        many_documents(201)
    with pytest.raises(ValidationError):
        KnowledgeSnapshot.model_validate({"revision": -1, "documents": []})
    with pytest.raises(ValidationError):
        KnowledgeAck.model_validate({"revision": 1, "documents": -1})
    schema = json.loads((SCHEMAS / "knowledge_request.schema.json").read_text(encoding="utf-8"))
    assert schema["properties"]["documents"]["maxItems"] == 200


def test_unknown_fields_in_a_request_are_ignored_so_the_contract_can_grow_within_1x() -> None:
    body = knowledge_json("snapshot.request.json")
    body["nuevo"] = {"cualquier": "cosa"}
    body["documents"][0]["otro"] = 1
    assert KnowledgeSnapshot.model_validate(body) == SNAPSHOT


# --- Lo que sale por el cable (AC-19) ------------------------------------------------------------------------------------------


def test_the_request_is_exactly_what_the_contract_describes(server: ScriptedServer) -> None:
    server.serve(Reply(200, OK))
    assert sync(client(server)) == KnowledgeAck.model_validate(OK)

    (seen,) = server.seen
    assert (seen.method, seen.path) == ("PUT", "/v1/knowledge")
    assert seen.headers["authorization"] == f"Bearer {API_KEY}"
    assert seen.headers["x-cuadre-contract-version"] == "1"
    assert seen.headers["x-request-id"] == RID
    assert seen.headers["content-type"] == "application/json"
    body = json.loads(seen.body)
    assert KnowledgeSnapshot.model_validate(body) == SNAPSHOT
    assert body["revision"] == 7 and len(body["documents"]) == 2
    schema = json.loads((SCHEMAS / "knowledge_request.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(body)


def test_the_endpoint_is_built_from_the_base_url_with_or_without_a_prefix_and_trailing_slash(
    server: ScriptedServer,
) -> None:
    for base, path in (
        (server.url, "/v1/knowledge"),
        (server.url + "/", "/v1/knowledge"),
        (server.url + "/agents/", "/agents/v1/knowledge"),
    ):
        server.serve(Reply(200, OK))
        sync(HttpAgentsClient(base, API_KEY))
        assert server.seen[0].path == path


def test_only_the_agents_key_is_ever_sent_never_the_service_key_nor_a_user_token(server: ScriptedServer) -> None:
    service_key = "SERVICE-KEY-DO-NOT-LEAK-0123456789"
    settings = make_settings(
        agents_base_url=server.url,
        agents_api_key=API_KEY,
        supabase_service_role_key=service_key,
        database_service_url="postgresql://cuadre_jobs:DB-PASSWORD-DO-NOT-LEAK@127.0.0.1:5/postgres",
        admin_password="ADMIN-PASSWORD-DO-NOT-LEAK",
    )
    server.serve(Reply(200, OK))
    sync(get_agents_client(settings))

    (seen,) = server.seen
    wire = "\n".join(f"{k}: {v}" for k, v in seen.headers.items()) + "\n" + seen.body.decode()
    for secret in (service_key, "DB-PASSWORD-DO-NOT-LEAK", "ADMIN-PASSWORD-DO-NOT-LEAK"):
        assert secret not in wire
    sent_by_us = set(seen.headers) - {"host", "accept-encoding", "connection", "user-agent", "content-length"}
    assert sent_by_us == {"authorization", "x-cuadre-contract-version", "x-request-id", "content-type", "accept"}


def test_proxies_from_the_environment_are_ignored(server: ScriptedServer, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(name, closed_port_url())
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    server.serve(Reply(200, OK))
    assert sync(client(server)).revision == 7


def test_an_empty_snapshot_empties_the_base_and_is_acknowledged(server: ScriptedServer) -> None:
    server.serve(Reply(200, knowledge_json("snapshot_empty.response.json")))
    ack = sync(client(server), EMPTY)
    assert (ack.revision, ack.documents) == (8, 0)
    assert json.loads(server.seen[0].body) == {"revision": 8, "documents": []}


def test_two_hundred_documents_travel_in_one_request(server: ScriptedServer) -> None:
    snapshot = many_documents(200)
    server.serve(Reply(200, {"revision": 200, "documents": 200}))
    assert sync(client(server), snapshot).documents == 200
    assert len(json.loads(server.seen[0].body)["documents"]) == 200


# --- Respuestas buenas y malas del servicio -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("reply", "code", "sync_code", "stale"),
    [
        (Reply(400, error_body()), FailureCode.internal, "agents_rejected", False),
        (Reply(422, error_body()), FailureCode.internal, "agents_rejected", False),
        (Reply(413, ""), FailureCode.payload_too_large, "agents_rejected", False),
        (Reply(415, ""), FailureCode.unsupported_media_type, "agents_rejected", False),
        (Reply(409, error_body()), FailureCode.agents_unavailable, "agents_unavailable", True),
        (Reply(401, error_body("unauthorized")), FailureCode.agents_unavailable, "agents_unavailable", False),
        (Reply(403, ""), FailureCode.agents_unavailable, "agents_unavailable", False),
        (Reply(404, ""), FailureCode.agents_unavailable, "agents_unavailable", False),
        (Reply(500, error_body("upstream_error")), FailureCode.upstream_error, "agents_unavailable", False),
        (Reply(503, ""), FailureCode.upstream_error, "agents_unavailable", False),
        (Reply(429, error_body("upstream_error")), FailureCode.upstream_error, "agents_unavailable", False),
    ],
    ids=lambda v: f"{v.status}" if isinstance(v, Reply) else None,
)
def test_status_mapping_and_no_retry_for_these(
    server: ScriptedServer, reply: Reply, code: FailureCode, sync_code: str, stale: bool
) -> None:
    sleeps: list[int] = []
    server.serve(reply)
    error = failure(client(server, sleeps))
    assert (error.code, error.http_status) == (code, reply.status)
    assert sync_error_code(error) == sync_code
    assert is_stale_revision(error) is stale
    assert len(server.seen) == 1 and sleeps == []


def test_the_documented_error_examples_map_as_the_contract_says(server: ScriptedServer) -> None:
    server.serve(Reply(400, knowledge_json("invalid_snapshot.error.json")))
    rejected = failure(client(server))
    assert (sync_error_code(rejected), rejected.trace_id) == ("agents_rejected", "trc_synthetic_0101")
    server.serve(Reply(409, knowledge_json("stale_revision.error.json")))
    stale = failure(client(server))
    assert is_stale_revision(stale) and stale.trace_id == "trc_synthetic_0102"


def test_the_message_of_the_agent_never_reaches_the_error(server: ScriptedServer) -> None:
    server.serve(Reply(400, error_body()))
    error = failure(client(server))
    assert "texto del agente" not in str(error) and "texto del agente" not in repr(error.__dict__)


def test_a_redirect_is_not_followed(server: ScriptedServer) -> None:
    server.serve(Reply(302, "", {"Location": "http://127.0.0.1:9/robar"}))
    error = failure(client(server))
    assert error.code is FailureCode.agents_unavailable
    assert len(server.seen) == 1


# --- Reintentos: el PUT es idempotente por `revision`, así que repetir es seguro (AC-21) -------------------------------------------


def test_a_single_502_is_retried_once_and_ends_well(server: ScriptedServer) -> None:
    sleeps: list[int] = []
    server.serve(Reply(502, error_body("upstream_error")), Reply(200, OK))
    assert sync(client(server, sleeps)).revision == 7
    assert len(server.seen) == 2 and sleeps == [500]
    assert server.seen[0].body == server.seen[1].body, "se repite exactamente la misma instantánea"
    assert server.seen[0].headers["x-request-id"] == server.seen[1].headers["x-request-id"] == RID


def test_two_502_in_a_row_are_retried_only_once(server: ScriptedServer) -> None:
    sleeps: list[int] = []
    server.serve(Reply(502, ""), Reply(502, ""), Reply(200, OK))
    assert failure(client(server, sleeps)).code is FailureCode.upstream_error
    assert len(server.seen) == 2 and sleeps == [500]
    assert server.script


@pytest.mark.parametrize(
    ("status", "retry_after", "pause"), [(429, "1", 1000), (429, "5", 5000), (502, "2", 2000), (502, None, 500)]
)
def test_the_retry_pause_follows_retry_after_up_to_five_seconds(
    server: ScriptedServer, status: int, retry_after: str | None, pause: int
) -> None:
    sleeps: list[int] = []
    headers = {} if retry_after is None else {"Retry-After": retry_after}
    server.serve(Reply(status, "", headers), Reply(200, OK))
    sync(client(server, sleeps))
    assert sleeps == [pause] and len(server.seen) == 2


@pytest.mark.parametrize(("status", "retry_after"), [(429, None), (429, "6"), (502, "30")])
def test_no_retry_when_the_service_asks_for_more_than_five_seconds_or_says_nothing_useful(
    server: ScriptedServer, status: int, retry_after: str | None
) -> None:
    sleeps: list[int] = []
    headers = {} if retry_after is None else {"Retry-After": retry_after}
    server.serve(Reply(status, "", headers), Reply(200, OK))
    assert failure(client(server, sleeps)).code is FailureCode.upstream_error
    assert len(server.seen) == 1 and sleeps == []


def test_a_409_is_never_retried(server: ScriptedServer) -> None:
    """Una revisión atrasada no mejora repitiéndola: otra sincronización más reciente ya está aplicada."""
    for headers in ({}, {"Retry-After": "1"}):  # con la cabecera, un 502 o un 429 sí se reintentarían: un 409 no
        sleeps: list[int] = []
        server.serve(Reply(409, error_body(), headers), Reply(200, OK))
        assert is_stale_revision(failure(client(server, sleeps)))
        assert len(server.seen) == 1 and sleeps == []


def test_a_refused_connection_is_retried_once_and_then_the_service_is_unavailable() -> None:
    sleeps: list[int] = []
    error = failure(HttpAgentsClient(closed_port_url(), API_KEY, sleep=sleeps.append))
    assert (error.code, error.http_status, sync_error_code(error)) == (
        FailureCode.agents_unavailable,
        None,
        "agents_unavailable",
    )
    assert sleeps == [500]


def test_a_timeout_is_never_retried_and_ends_in_time(server: ScriptedServer) -> None:
    sleeps: list[int] = []
    server.serve(Reply(200, OK, delay_ms=2000), Reply(200, OK))
    began = time.monotonic()
    error = failure(client(server, sleeps, timeout_ms=300))
    assert error.code is FailureCode.timeout and sync_error_code(error) == "agents_unavailable"
    assert time.monotonic() - began < 1.5
    assert len(server.seen) == 1 and sleeps == []


def test_the_retry_is_skipped_when_there_is_no_budget_left_for_it(server: ScriptedServer) -> None:
    sleeps: list[int] = []
    server.serve(Reply(502, ""), Reply(200, OK))
    assert failure(client(server, sleeps, timeout_ms=3000)).code is FailureCode.upstream_error
    assert len(server.seen) == 1 and sleeps == []


def test_the_total_budget_also_covers_the_time_between_chunks(server: ScriptedServer) -> None:
    jump = [0]
    server.on_request = lambda: jump.__setitem__(0, 10**12)
    server.serve(Reply(200, OK))
    c = HttpAgentsClient(server.url, API_KEY, timeout_ms=45_000, clock_ns=lambda: time.monotonic_ns() + jump[0])
    assert failure(c).code is FailureCode.timeout


# --- Respuestas que no cumplen el contrato (AC-20) ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(b"", id="vacío"),
        pytest.param("{no es json", id="json roto"),
        pytest.param(b"\xff\xfe\x00", id="no es utf-8"),
        pytest.param([], id="una lista"),
        pytest.param({}, id="objeto vacío"),
        pytest.param({"revision": 7}, id="falta documents"),
        pytest.param({"documents": 2}, id="falta revision"),
        pytest.param({"revision": "7", "documents": 2}, id="revisión como cadena"),
        pytest.param({"revision": 7, "documents": "2"}, id="documentos como cadena"),
        pytest.param({"revision": 7.5, "documents": 2}, id="revisión decimal"),
        pytest.param({"revision": True, "documents": 2}, id="revisión booleana"),
        pytest.param({"revision": -7, "documents": 2}, id="revisión negativa"),
        pytest.param({"revision": 7, "documents": -2}, id="documentos negativos"),
        pytest.param({"revision": None, "documents": None}, id="nulos"),
    ],
)
def test_an_invalid_ack_is_invalid_response_and_is_not_retried(server: ScriptedServer, body: Any) -> None:
    sleeps: list[int] = []
    server.serve(Reply(200, body), Reply(200, OK))
    error = failure(client(server, sleeps))
    assert (error.code, sync_error_code(error)) == (FailureCode.invalid_response, "agents_invalid_response")
    assert len(server.seen) == 1 and sleeps == []
    assert error.__cause__ is None and error.__suppress_context__  # el texto de ValidationError lleva datos recibidos


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"revision": 8, "documents": 2}, id="otra revisión"),
        pytest.param({"revision": 6, "documents": 2}, id="revisión anterior"),
        pytest.param({"revision": 7, "documents": 1}, id="menos documentos"),
        pytest.param({"revision": 7, "documents": 3}, id="más documentos"),
        pytest.param({"revision": 7, "documents": 0}, id="vacía sin serlo"),
    ],
)
def test_an_ack_that_does_not_repeat_what_was_sent_is_invalid_response(server: ScriptedServer, body: Any) -> None:
    """Es una respuesta bien formada pero que no confirma lo enviado: no se da nada por sincronizado."""
    sleeps: list[int] = []
    server.serve(Reply(200, body), Reply(200, OK))
    error = failure(client(server, sleeps))
    assert (error.code, error.http_status) == (FailureCode.invalid_response, 200)
    assert sync_error_code(error) == "agents_invalid_response"
    assert len(server.seen) == 1 and sleeps == []


def padded_valid_body(total_bytes: int) -> bytes:
    text = json.dumps(OK).encode()
    return text + b" " * (total_bytes - len(text))


def test_a_valid_body_over_one_mebibyte_is_rejected_but_exactly_one_mebibyte_is_accepted(
    server: ScriptedServer,
) -> None:
    server.serve(Reply(200, padded_valid_body(http_module.MAX_RESPONSE_BYTES)))
    assert sync(client(server)).revision == 7
    server.serve(Reply(200, padded_valid_body(http_module.MAX_RESPONSE_BYTES + 1)))
    assert failure(client(server)).code is FailureCode.invalid_response


def test_unknown_fields_in_the_ack_are_ignored(server: ScriptedServer) -> None:
    server.serve(Reply(200, {**OK, "indexed_in_ms": 12, "nota": {"cualquier": "cosa"}}))
    assert sync(client(server)) == KnowledgeAck.model_validate(OK)


# --- Sin datos de los documentos en los registros (NFR-11, D-08) -----------------------------------------------------------------

SECRETS = [
    "Real Decreto 1619/2012",  # título
    "Cómo emitir una factura",  # título
    "Texto sintético de ejemplo",  # texto
    "Entra en Facturas",  # texto
    "boe.es",  # URL
    "BOE-A-2012-14696",  # URL
    API_KEY,
    "texto del agente",
]


def test_logs_never_contain_titles_texts_urls_nor_the_key(server: ScriptedServer) -> None:
    scenarios = [
        Reply(200, OK),
        Reply(200, {"revision": 8, "documents": 2}),
        Reply(200, {"revision": "x"}),
        Reply(400, error_body()),
        Reply(409, error_body()),
        Reply(401, error_body("unauthorized")),
        Reply(502, error_body("upstream_error")),
        Reply(200, OK, delay_ms=1000),
    ]
    with captured_logs("cuadre", "cuadre.agents") as records:
        for reply in scenarios:
            server.serve(reply, Reply(502, ""))
            with contextlib.suppress(AgentsError):
                c = client(server, timeout_ms=300) if reply.delay_ms else client(server)
                c.sync_knowledge(SNAPSHOT, request_id=RID)

    text = rendered(records)
    assert records, "el cliente debe registrar lo que hace"
    for needle in SECRETS:
        assert needle not in text, f"el registro contiene {needle!r}"
    assert all(getattr(r, "request_id", RID) == RID for r in records)
    outcomes = {getattr(r, "outcome", None) for r in records}
    assert {"ok", "invalid_response", "internal", "agents_unavailable", "upstream_error", "timeout"} <= outcomes
    ok = next(r for r in records if getattr(r, "outcome", None) == "ok")
    assert (ok.getMessage(), ok.revision, ok.documents) == ("agents_knowledge", 7, 2)


def test_each_contract_logs_under_its_own_event_name(server: ScriptedServer) -> None:
    """El refactor del cliente compartió el envío con C1: cada uno conserva su nombre de evento (los paneles y las alertas dependen de él)."""
    with captured_logs("cuadre.agents") as records:
        server.serve(Reply(502, ""), Reply(200, OK))
        sync(client(server))
        server.serve(Reply(500, ""))
        with contextlib.suppress(AgentsError):
            sync(client(server))
    assert {r.getMessage() for r in records} == {"agents_knowledge_retry", "agents_knowledge"}


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"revision": "x"}, id="forma errónea"),
        pytest.param({"revision": 8, "documents": 2}, id="otra revisión"),
    ],
)
def test_a_bad_ack_is_logged_under_the_knowledge_event_and_never_under_the_one_of_c1(
    server: ScriptedServer, body: dict[str, Any]
) -> None:
    server.serve(Reply(200, body))
    with captured_logs("cuadre.agents") as records:
        failure(client(server))
    assert [(r.getMessage(), r.outcome) for r in records] == [("agents_knowledge", "invalid_response")]


def test_a_rejected_key_is_logged_as_a_configuration_error(server: ScriptedServer) -> None:
    server.serve(Reply(401, error_body("unauthorized")))
    with captured_logs("cuadre.agents") as records:
        failure(client(server))
    assert [r.getMessage() for r in records if r.levelname == "ERROR"] == ["agents_auth_rejected"]


# --- check_ack y sync_error_code (puros) ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("revision", "documents", "ok"),
    [(7, 2, True), (8, 2, False), (6, 2, False), (7, 1, False), (7, 3, False), (0, 0, False)],
)
def test_check_ack_requires_the_same_revision_and_document_count(revision: int, documents: int, ok: bool) -> None:
    ack = KnowledgeAck(revision=revision, documents=documents)
    if ok:
        check_ack(SNAPSHOT, ack)
    else:
        with pytest.raises(AgentsError) as caught:
            check_ack(SNAPSHOT, ack)
        assert (caught.value.code, caught.value.http_status) == (FailureCode.invalid_response, 200)


def test_check_ack_accepts_an_empty_snapshot_only_with_zero_documents() -> None:
    check_ack(EMPTY, KnowledgeAck(revision=8, documents=0))
    with pytest.raises(AgentsError):
        check_ack(EMPTY, KnowledgeAck(revision=8, documents=1))


@pytest.mark.parametrize(
    ("code", "status", "expected"),
    [
        (FailureCode.invalid_response, 200, "agents_invalid_response"),
        (FailureCode.invalid_response, None, "agents_invalid_response"),
        (FailureCode.internal, 400, "agents_rejected"),
        (FailureCode.internal, 422, "agents_rejected"),
        (FailureCode.payload_too_large, 413, "agents_rejected"),
        (FailureCode.unsupported_media_type, 415, "agents_rejected"),
        (FailureCode.agents_unavailable, 409, "agents_unavailable"),
        (FailureCode.agents_unavailable, 401, "agents_unavailable"),
        (FailureCode.agents_unavailable, None, "agents_unavailable"),
        (FailureCode.upstream_error, 502, "agents_unavailable"),
        (FailureCode.upstream_error, 429, "agents_unavailable"),
        (FailureCode.timeout, None, "agents_unavailable"),
        (FailureCode.internal, None, "agents_unavailable"),
    ],
)
def test_sync_error_code_maps_every_failure_to_one_of_the_three_stored_codes(
    code: FailureCode, status: int | None, expected: str
) -> None:
    assert sync_error_code(AgentsError(code, http_status=status)) == expected


def test_is_stale_revision_is_only_a_409() -> None:
    assert is_stale_revision(AgentsError(FailureCode.agents_unavailable, http_status=409))
    for status in (None, 400, 401, 422, 500):
        assert not is_stale_revision(AgentsError(FailureCode.agents_unavailable, http_status=status))


# --- El cliente simulado -------------------------------------------------------------------------------------------------------


def test_the_fake_applies_the_snapshot_acknowledges_it_and_remembers_it() -> None:
    fake = FakeAgentsClient()
    assert fake.last_knowledge is None
    ack = sync(fake)
    assert (ack.revision, ack.documents) == (7, 2)
    assert fake.last_knowledge == SNAPSHOT
    assert fake.knowledge_applied == SNAPSHOT


def test_the_fake_keeps_copies_so_changing_the_original_does_not_change_what_it_remembers() -> None:
    fake = FakeAgentsClient()
    snapshot = knowledge_snapshot("snapshot")
    sync(fake, snapshot)
    snapshot.documents[0].title = "cambiado después"
    assert fake.last_knowledge is not None and fake.last_knowledge.documents[0].title != "cambiado después"
    assert fake.knowledge_applied is not None and fake.knowledge_applied.documents[0].title != "cambiado después"


def test_the_fake_remembers_only_the_last_fifty_calls() -> None:
    fake = FakeAgentsClient()
    for revision in range(MAX_RECORDED_CALLS + 10):
        sync(fake, KnowledgeSnapshot(revision=revision, documents=[]))
    assert len(fake.knowledge_calls) == MAX_RECORDED_CALLS
    assert fake.last_knowledge is not None and fake.last_knowledge.revision == MAX_RECORDED_CALLS + 9


def test_the_fake_behaves_like_the_agent_with_repeated_and_stale_revisions() -> None:
    fake = FakeAgentsClient()
    sync(fake, KnowledgeSnapshot(revision=5, documents=[]))
    sync(fake, KnowledgeSnapshot(revision=5, documents=[]))  # la misma revisión: se repite sin cambios
    sync(fake, KnowledgeSnapshot(revision=6, documents=[]))
    with pytest.raises(AgentsError) as caught:
        sync(fake, KnowledgeSnapshot(revision=5, documents=[]))
    assert is_stale_revision(caught.value) and sync_error_code(caught.value) == "agents_unavailable"
    assert fake.knowledge_applied is not None and fake.knowledge_applied.revision == 6, "lo atrasado no se aplica"


def test_the_fake_with_a_script_serves_acks_and_errors_in_order_and_then_runs_out() -> None:
    boom = AgentsError(FailureCode.upstream_error, http_status=502, trace_id="trc_x")
    fake = FakeAgentsClient(knowledge_script=[boom, KnowledgeAck(revision=7, documents=2)])
    with pytest.raises(AgentsError) as first:
        sync(fake)
    assert first.value is not boom, "se lanza una instancia nueva, no la del guion"
    assert (first.value.code, first.value.http_status, first.value.trace_id) == (
        FailureCode.upstream_error,
        502,
        "trc_x",
    )
    assert sync(fake).documents == 2
    with pytest.raises(FakeScriptExhausted):
        sync(fake)
    assert len(fake.knowledge_calls) == 3


def test_the_fake_hands_out_a_copy_of_each_scripted_ack() -> None:
    scripted = KnowledgeAck(revision=7, documents=2)
    fake = FakeAgentsClient(knowledge_script=[scripted])
    returned = sync(fake)
    returned.documents = 99
    assert scripted == KnowledgeAck(revision=7, documents=2), "el guion no se ve afectado por lo que haga quien llama"


def test_the_fake_with_a_script_does_not_track_revisions() -> None:
    fake = FakeAgentsClient(
        knowledge_script=[KnowledgeAck(revision=5, documents=0), KnowledgeAck(revision=3, documents=0)]
    )
    sync(fake, KnowledgeSnapshot(revision=5, documents=[]))
    sync(fake, KnowledgeSnapshot(revision=3, documents=[]))
    assert fake.knowledge_applied is None


@pytest.mark.parametrize("ack", [KnowledgeAck(revision=8, documents=2), KnowledgeAck(revision=7, documents=1)])
def test_the_fake_rejects_an_incoherent_ack_exactly_as_the_http_client_does(
    server: ScriptedServer, ack: KnowledgeAck
) -> None:
    fake_error = failure(FakeAgentsClient(knowledge_script=[ack]))
    server.serve(Reply(200, ack.model_dump()))
    http_error = failure(client(server))
    assert (
        (fake_error.code, fake_error.http_status)
        == (http_error.code, http_error.http_status)
        == (FailureCode.invalid_response, 200)
    )


# --- Paridad con los ejemplos del contrato -------------------------------------------------------------------------------------


def test_every_example_file_is_decided_here() -> None:
    """Un ejemplo nuevo en la carpeta sin decidir dónde se usa hace fallar esto."""
    names = {p.name for p in KNOWLEDGE_EXAMPLES.iterdir()}
    assert names == {
        "snapshot.request.json",
        "snapshot.response.json",
        "snapshot_empty.request.json",
        "snapshot_empty.response.json",
        "invalid_snapshot.error.json",
        "stale_revision.error.json",
    }


@pytest.mark.parametrize("name", ["snapshot", "snapshot_empty"])
def test_the_http_client_accepts_each_response_example_as_the_fake_serves_it(server: ScriptedServer, name: str) -> None:
    snapshot = knowledge_snapshot(name)
    server.serve(Reply(200, knowledge_json(f"{name}.response.json")))
    over_http = sync(HttpAgentsClient(server.url, API_KEY), snapshot)
    from_fake = sync(FakeAgentsClient(), snapshot)
    assert over_http == from_fake == KnowledgeAck.model_validate(knowledge_json(f"{name}.response.json"))
