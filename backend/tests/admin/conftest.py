"""Fixtures de la API de administración: la aplicación REAL con base de datos real y un agente de prueba controlable (SPEC-W-015 hito 4).

Los tokens son los de la clave de prueba de `tests/api/conftest.py`. Los datos son sintéticos y reconocibles.

La base de pruebas no se limpia entre tests y los documentos publicados cuentan para el tope de 200: al terminar cada prueba se **retiran** los que
quedaron publicados (un publicado no se borra; retirado no cuenta). Las filas de relleno de las pruebas del tope se borran con un `session_replication_role`
que solo vale para esa conexión.
"""

import os
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

import httpx2 as httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg import Connection
from psycopg.rows import DictRow

from cuadre.agents import FakeAgentsClient
from cuadre.core.auth import JwksTokenVerifier
from cuadre.main import create_app
from cuadre_contracts import KnowledgeAck, KnowledgeSnapshot
from tests.agents.support import make_settings
from tests.api.conftest import FakeJwksClient, Signer, jwks_client, signer  # noqa: F401 - fixtures de otro conftest
from tests.support import Cast, Person

Handler = Callable[[KnowledgeSnapshot, int], KnowledgeAck | None]


class CallbackAgent(FakeAgentsClient):
    """El agente simulado de siempre, pero cada llamada a `sync_knowledge` pasa antes por `handler(snapshot, número_de_llamada)`.

    El handler puede lanzar (un `AgentsError`, o cualquier otra cosa), hacer algo mientras «el agente trabaja» (otra publicación, mirar el pool de conexiones)
    o devolver un ack; si devuelve `None`, responde el agente simulado normal.
    """

    def __init__(self, handler: Handler) -> None:
        super().__init__()
        self.handler = handler
        self.sync_calls = 0
        self.request_ids: list[str] = []

    def sync_knowledge(self, snapshot: KnowledgeSnapshot, *, request_id: str) -> KnowledgeAck:
        self.sync_calls += 1
        self.request_ids.append(request_id)
        answer = self.handler(snapshot, self.sync_calls)
        if answer is None:
            return super().sync_knowledge(snapshot, request_id=request_id)
        self.knowledge_calls.append(snapshot.model_copy(deep=True))
        return answer


@dataclass
class Api:
    app: FastAPI
    client: TestClient
    signer: Signer
    cast: Cast

    @property
    def agents(self) -> FakeAgentsClient:
        agent: FakeAgentsClient = self.app.state.agents_client
        return agent

    def use_agent(self, agent: FakeAgentsClient) -> FakeAgentsClient:
        self.app.state.agents_client = agent
        return agent

    def request(self, method: str, url: str, person: Person | None, **kwargs: Any) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self.signer.token(person)}"} if person is not None else {}
        return self.client.request(method, url, headers=headers, **kwargs)

    def admin(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        """La petición hecha por el administrador del reparto (`adan`)."""
        return self.request(method, url, self.cast.adan, **kwargs)

    # --- Base de conocimiento ---

    def create_doc(self, **over: Any) -> dict[str, Any]:
        """Un borrador válido creado por la API. Devuelve el documento."""
        body = {**help_doc(), **over}
        response = self.admin("POST", "/api/admin/knowledge", json=body)
        assert response.status_code == 201, response.text
        document: dict[str, Any] = response.json()
        return document

    def publish(self, doc_id: str) -> dict[str, Any]:
        response = self.admin("POST", f"/api/admin/knowledge/{doc_id}/publish")
        assert response.status_code == 200, response.text
        result: dict[str, Any] = response.json()
        return result

    def sync_state(self) -> dict[str, Any]:
        response = self.admin("GET", "/api/admin/knowledge-sync")
        assert response.status_code == 200, response.text
        state: dict[str, Any] = response.json()
        return state


def help_doc(**over: Any) -> dict[str, Any]:
    """Un documento `app_help` válido; el título lleva un sufijo único para reconocerlo en las listas."""
    values: dict[str, Any] = {
        "kind": "app_help",
        "title": f"Cómo emitir una factura {uuid.uuid4().hex[:8]}",
        "body": "Texto sintético de ejemplo. Entra en Facturas y pulsa Nueva factura.",
    }
    return {**values, **over}


def official_doc(**over: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "kind": "official",
        "title": f"Real Decreto 1619/2012 {uuid.uuid4().hex[:8]}",
        "publisher": "BOE",
        "url": "https://www.boe.es/buscar/act.php?id=BOE-A-2012-14696",
        "valid_as_of": "2026-09-01",
        "body": "Texto sintético de ejemplo. Menciones obligatorias de una factura.",
    }
    return {**values, **over}


@pytest.fixture
def app(jwks_client: FakeJwksClient) -> FastAPI:  # noqa: F811
    application = create_app(
        make_settings(database_url=os.environ["DATABASE_URL"], supabase_url=os.environ["SUPABASE_URL"])
    )
    application.state.token_verifier = JwksTokenVerifier(os.environ["SUPABASE_URL"], jwk_client=jwks_client)
    application.state.agents_client = FakeAgentsClient()
    return application


@pytest.fixture
def api(app: FastAPI, signer: Signer, cast: Cast, admin: Connection[DictRow]) -> Iterator[Api]:  # noqa: F811
    with TestClient(app, raise_server_exceptions=False) as client:
        try:
            yield Api(app, client, signer, cast)
        finally:
            # Lo publicado por esta prueba se retira: no cuenta para el tope de 200 de las siguientes. El trigger deja pasar ese cambio.
            admin.execute(
                "update public.kb_documents set status = 'retired', retired_at = now(), updated_at = now() where status = 'published'"
            )


@pytest.fixture
def filler(admin: Connection[DictRow]) -> Iterator[Callable[[int], str]]:
    """`filler(n)` inserta `n` documentos publicados de relleno (confirmados, saltando las funciones) y devuelve su marca; al terminar los borra."""
    marks: list[str] = []

    def insert(count: int) -> str:
        mark = f"relleno-{uuid.uuid4().hex[:10]}"
        marks.append(mark)
        admin.execute(
            "insert into public.kb_documents (document_key, version, kind, title, body, status, published_at) "
            "select gen_random_uuid(), 1, 'app_help', %s || ' ' || g, 'Texto de relleno', 'published', now() from generate_series(1, %s) g",
            (mark, count),
        )
        return mark

    try:
        yield insert
    finally:
        try:
            # Los publicados no se borran (trigger): para limpiar, esta conexión y solo ella se salta los triggers.
            admin.execute("set session_replication_role = replica")
            for mark in marks:
                admin.execute("delete from public.kb_documents where title like %s", (mark + "%",))
        finally:
            admin.execute("set session_replication_role = origin")


def account_suffix(person: Person) -> str:
    """El trozo único de los correos del reparto (`alicia.<sufijo>@example.test`): buscarlo da las cinco cuentas del test."""
    return person.email.split(".", 1)[1].split("@", 1)[0]
