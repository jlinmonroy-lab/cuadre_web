"""Fixtures del servidor MCP: la aplicación REAL con base de datos real, un cliente que habla JSON-RPC y un registro de lecturas que cada prueba controla.

Los tokens los emite `issue_token` con el secreto de prueba; los datos son sintéticos. En producción las herramientas aún no tienen lecturas (hitos 5 y 6):
las pruebas del circuito inyectan sus propios handlers con `serve(...)`.
"""

import json
import os
import uuid
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg import Connection
from psycopg.rows import DictRow

from cuadre.core.auth import JwksTokenVerifier
from cuadre.main import create_app
from cuadre.mcp.registry import ToolHandler
from cuadre.mcp.service import McpService
from cuadre.mcp.token import issue_token
from cuadre.mcp.tools import build_handlers
from cuadre_contracts.mcp_tools import ResumenPeriodoOutput
from tests.agents.support import make_settings
from tests.api.conftest import FakeJwksClient, Signer, jwks_client, signer  # noqa: F401 - fixtures de otro conftest
from tests.support import Cast, Person

SECRET = "m" * 40
PREVIOUS = "p" * 40
EXAMPLES = Path(__file__).resolve().parents[3] / "contracts" / "examples" / "mcp"
URL = "http://localhost:8000/mcp"


def example_output(tool: str) -> dict[str, Any]:
    return json.loads((EXAMPLES / f"{tool}.example.json").read_text(encoding="utf-8"))["output"]


def valid_summary(conn: Connection[DictRow], params: Any) -> ResumenPeriodoOutput:  # noqa: ARG001 - la firma de un handler
    return ResumenPeriodoOutput.model_validate(example_output("resumen_anio"))


@dataclass
class McpApi:
    app: FastAPI
    client: TestClient
    cast: Cast
    signer: Signer
    seen: list[dict[str, Any]] = field(default_factory=list)

    def token(
        self, person: Person, *, ago: float = 0, secret: str = SECRET, conversation: uuid.UUID | None = None
    ) -> str:
        issued = self.app.state.clock.now() - timedelta(
            seconds=ago
        )  # el reloj de la aplicación: en las pruebas con fecha fija, la suya
        return issue_token(secret, person.id, conversation or uuid.uuid4(), issued)

    def post(self, body: Any, token: str | None = None, *, headers: dict[str, str] | None = None) -> Any:
        sent = dict(headers or {})
        sent.setdefault("Content-Type", "application/json")
        if token is not None:
            sent["Authorization"] = f"Bearer {token}"
        content = body if isinstance(body, bytes | str) else json.dumps(body)
        return self.client.post("/mcp", content=content, headers=sent)

    def rpc(self, method: str, params: dict[str, Any] | None, token: str | None, *, rid: int = 1) -> Any:
        body: dict[str, Any] = {"jsonrpc": "2.0", "id": rid, "method": method}
        if params is not None:
            body["params"] = params
        return self.post(body, token)

    def call(self, name: str, arguments: Any, token: str) -> Any:
        return self.rpc("tools/call", {"name": name, "arguments": arguments}, token)

    def web(self, method: str, url: str, person: Person) -> Any:
        """Una petición de la API normal de la web, con el JWT de Supabase de la persona (para comprobar lo que ven ella o su gestor)."""
        return self.client.request(method, url, headers={"Authorization": f"Bearer {self.signer.token(person)}"})

    def use_clock(self, clock: Any) -> None:
        """Pone un reloj fijo en la aplicación y en el servidor MCP (que lo recibe al arrancar): para las pruebas que dependen de «hoy»."""
        self.app.state.clock = clock
        pool, config = self.app.state.db_pool, self.app.state.mcp_config
        self.app.state.mcp_service = McpService(pool, config, clock, build_handlers(pool, clock))

    def serve(self, handlers: Mapping[str, ToolHandler]) -> None:
        """Sustituye las lecturas del servidor (los hitos 5 y 6 aún no existen en este punto)."""
        old: McpService = self.app.state.mcp_service
        self.app.state.mcp_service = McpService(
            self.app.state.db_pool, self.app.state.mcp_config, self.app.state.clock, handlers
        )
        self.seen.append({"replaced": old is not None})


def build_app(jwks: FakeJwksClient, **overrides: Any) -> FastAPI:
    values: dict[str, Any] = {
        "database_url": os.environ["DATABASE_URL"],
        "supabase_url": os.environ["SUPABASE_URL"],
        "mcp_public_url": URL,
        "mcp_token_secret": SECRET,
        "mcp_token_secret_previous": PREVIOUS,
    }
    application = create_app(make_settings(**{**values, **overrides}))
    application.state.token_verifier = JwksTokenVerifier(os.environ["SUPABASE_URL"], jwk_client=jwks)
    return application


@pytest.fixture
def app(jwks_client: FakeJwksClient) -> FastAPI:  # noqa: F811
    return build_app(jwks_client)


@pytest.fixture
def mcp(app: FastAPI, cast: Cast, signer: Signer) -> Iterator[McpApi]:  # noqa: F811
    with TestClient(app, raise_server_exceptions=False) as client:
        yield McpApi(app, client, cast, signer)


@pytest.fixture
def audit(admin: Connection[DictRow]) -> Callable[[Person], list[dict[str, Any]]]:
    def rows(person: Person) -> list[dict[str, Any]]:
        return admin.execute(
            "select category::text as category, actor_id, actor_role::text as actor_role, owner_id, entity_type, entity_id, metadata "
            "from public.activity_log where owner_id = %s and action = 'agent.tool_called' order by id",
            (person.id,),
        ).fetchall()

    return rows
