"""SPEC-W-011 hito 7 · D-13 y AC-24 (parte de la web): el agente de E2E llama DE VERDAD al `/mcp` real con el token que recibe.

La aplicación real (con la base real y los datos de `story`) se sirve con uvicorn en un puerto libre; el agente de E2E
(`tests/agents/e2e_server.py`) recibe la petición de chat con `mcp_url` y `X-User-Token` por `HttpAgentsClient`, como en el E2E.
"""

import socket
import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest
import uvicorn
from psycopg import Connection
from psycopg.rows import DictRow

from cuadre.agents.http import HttpAgentsClient
from cuadre_contracts import ChatRequest
from tests.agents.e2e_server import (
    TOOL_FAILED_MESSAGE,
    AgentsServer,
    InvalidToolMarker,
    ToolFailed,
    ToolMarker,
    call_mcp_tool,
    parse_tool_marker,
)
from tests.agents.support import API_KEY, chat_request, drain_frames, event_names
from tests.api.test_monthly_api import TODAY, story
from tests.clocks import FixedClock
from tests.mcp.conftest import McpApi
from tests.support import Cast, Pool


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


@pytest.fixture
def served(mcp: McpApi, admin: Connection[DictRow], app_pool: Pool, service_pool: Pool, cast: Cast) -> Iterator[str]:
    """La URL de `/mcp` de la aplicación real servida por HTTP (el pool y el servicio ya los abrió el `TestClient` de `mcp`)."""
    mcp.use_clock(FixedClock(TODAY))
    story(admin, app_pool, service_pool, cast.alicia)
    port = free_port()
    server = uvicorn.Server(
        uvicorn.Config(mcp.client.app, host="127.0.0.1", port=port, lifespan="off", log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "uvicorn no arrancó"
        time.sleep(0.02)
    yield f"http://127.0.0.1:{port}/mcp"
    server.should_exit = True
    thread.join(10)


@pytest.fixture
def agent() -> Iterator[AgentsServer]:
    srv = AgentsServer(0, API_KEY)
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


def asking(text: str, mcp_url: str | None) -> ChatRequest:
    base = chat_request("chat").model_dump(mode="json")
    base["messages"] = [{"role": "user", "content": text}]
    base["mcp_url"] = mcp_url
    return ChatRequest.model_validate(base)


def chat(agent: AgentsServer, text: str, mcp_url: str, token: str) -> tuple[list[Any], BaseException | None]:
    client = HttpAgentsClient(agent.url, API_KEY)
    return drain_frames(client.stream_chat(asking(text, mcp_url), request_id="req-e2e-mcp", user_token=token))


def reply_text(frames: list[Any]) -> str:
    return "".join(f.root.data.delta for f in frames if f.root.event == "token")


# --- El marcador ------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("[tool:resumen_mes;anio=2026;mes=9]", ToolMarker("resumen_mes", {"anio": 2026, "mes": 9}, None)),
        ("¿Cuánto? [tool:resumen_anio;anio=2026] gracias", ToolMarker("resumen_anio", {"anio": 2026}, None)),
        (
            "[tool:buscar_facturas;tipo=emitida;desde=2026-09-01;cliente=Acme]",
            ToolMarker("buscar_facturas", {"tipo": "emitida", "desde": "2026-09-01", "cliente": "Acme"}, None),
        ),
        (
            "[tool:resumen_mes;anio=2026;mes=9;fallo=token]",
            ToolMarker("resumen_mes", {"anio": 2026, "mes": 9}, "token"),
        ),
        (
            "[tool:resumen_mes;fallo=origen;anio=2026;mes=9]",
            ToolMarker("resumen_mes", {"anio": 2026, "mes": 9}, "origen"),
        ),
        ("[tool:gastos_por_categoria]", ToolMarker("gastos_por_categoria", {}, None)),
    ],
)
def test_the_tool_marker_is_read_from_the_message(text: str, expected: ToolMarker) -> None:
    assert parse_tool_marker(text) == expected


@pytest.mark.parametrize("text", ["sin marcador", "[fixture:answer_with_tool]", "[tool:]", "[tool:Resumen]"])
def test_a_message_without_a_tool_marker_has_none(text: str) -> None:
    assert parse_tool_marker(text) is None


@pytest.mark.parametrize(
    "text", ["[tool:resumen_mes;fallo=red]", "[tool:resumen_mes;anio=1;anio=2]", "[tool:x;fallo=token;fallo=origen]"]
)
def test_a_badly_written_tool_marker_is_an_error(text: str) -> None:
    with pytest.raises(InvalidToolMarker):
        parse_tool_marker(text)


# --- La llamada de verdad ------------------------------------------------------------------------------------------------------


def test_the_agent_calls_mcp_with_the_token_and_answers_with_the_figure_of_the_month(
    mcp: McpApi, served: str, agent: AgentsServer, cast: Cast, audit: Any
) -> None:
    frames, failure = chat(
        agent, "¿Cómo va septiembre? [tool:resumen_mes;anio=2026;mes=9]", served, mcp.token(cast.alicia)
    )
    assert failure is None
    names = event_names(frames)
    assert names[:2] == ["tool_call", "tool_call"] and names[-2:] == ["usage", "done"]
    assert names[2:-2] and set(names[2:-2]) == {"token"}
    assert [(f.root.data.name, f.root.data.status) for f in frames if f.root.event == "tool_call"] == [
        ("resumen_mes", "started"),
        ("resumen_mes", "finished"),
    ]
    text = reply_text(frames)
    assert (
        text.startswith("Según tus datos (resumen_mes):") and "200000" in text
    )  # los ingresos de septiembre de `story`
    (row,) = audit(cast.alicia)  # la lectura la hizo esta persona, con su token, por `/mcp`
    assert (row["entity_id"], row["metadata"]["params"], row["metadata"]["ok"]) == (
        "resumen_mes",
        {"anio": 2026, "mes": 9},
        True,
    )


def test_another_person_token_reads_another_person_data(
    mcp: McpApi, served: str, agent: AgentsServer, cast: Cast
) -> None:
    frames, _ = chat(agent, "[tool:resumen_mes;anio=2026;mes=9]", served, mcp.token(cast.beto))
    assert [f.root.data.status for f in frames if f.root.event == "tool_call"] == [
        "started",
        "failed",
    ]  # Beto no tiene datos
    assert "200000" not in reply_text(frames)


@pytest.mark.parametrize(
    "marker",
    [
        "[tool:resumen_mes;anio=2026;mes=9;fallo=token]",  # 401
        "[tool:resumen_mes;anio=2026;mes=9;fallo=origen]",  # 403
        "[tool:resumen_mes;anio=2026;mes=1]",  # `no_data`: antes de la primera actividad
        "[tool:resumen_mes;anio=2026;mes=13]",  # `invalid_params`
        "[tool:no_existe]",  # no está en `tools/list`
    ],
)
def test_a_401_a_403_or_a_tool_error_ends_in_the_tool_error_of_the_chat(
    mcp: McpApi, served: str, agent: AgentsServer, cast: Cast, marker: str
) -> None:
    frames, failure = chat(agent, marker, served, mcp.token(cast.alicia))
    assert failure is None
    assert event_names(frames) == ["tool_call", "tool_call", "error"]
    assert frames[1].root.data.status == "failed"
    assert (frames[2].root.data.code, frames[2].root.data.message) == ("tool_error", TOOL_FAILED_MESSAGE)


def test_an_expired_token_is_a_401_and_a_tool_error(mcp: McpApi, served: str, agent: AgentsServer, cast: Cast) -> None:
    frames, _ = chat(agent, "[tool:resumen_mes;anio=2026;mes=9]", served, mcp.token(cast.alicia, ago=400))
    assert event_names(frames)[-1] == "error" and frames[-1].root.data.code == "tool_error"


def test_it_only_calls_a_local_mcp(mcp: McpApi, agent: AgentsServer, cast: Cast) -> None:
    frames, _ = chat(agent, "[tool:resumen_mes;anio=2026;mes=9]", "https://example.com/mcp", mcp.token(cast.alicia))
    assert event_names(frames) == ["tool_call", "tool_call", "error"]


def test_an_mcp_that_does_not_answer_is_a_tool_error(mcp: McpApi, agent: AgentsServer, cast: Cast) -> None:
    frames, _ = chat(
        agent, "[tool:resumen_mes;anio=2026;mes=9]", f"http://127.0.0.1:{free_port()}/mcp", mcp.token(cast.alicia)
    )
    assert event_names(frames) == ["tool_call", "tool_call", "error"]


def test_a_tool_marker_without_mcp_or_badly_written_is_a_bad_request(agent: AgentsServer) -> None:
    import httpx2 as httpx

    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "X-Cuadre-Contract-Version": "1",
        "X-Request-Id": "req-e2e",
        "Content-Type": "application/json",
    }
    without = asking("[tool:resumen_mes;anio=2026;mes=9]", None).model_dump_json().encode()
    assert httpx.post(f"{agent.url}/v1/chat", content=without, headers=headers, timeout=10).status_code == 400
    bad = asking("[tool:resumen_mes;fallo=red]", "http://127.0.0.1:1/mcp").model_dump_json().encode()
    response = httpx.post(f"{agent.url}/v1/chat", content=bad, headers={**headers, "X-User-Token": "t"}, timeout=10)
    assert response.status_code == 400


def test_it_writes_nothing_about_the_token_or_the_message(
    mcp: McpApi, served: str, agent: AgentsServer, cast: Cast, capfd: pytest.CaptureFixture[str]
) -> None:
    token = mcp.token(cast.alicia)
    chat(agent, "MENSAJE-SECRETO [tool:resumen_mes;anio=2026;mes=9]", served, token)
    out, err = capfd.readouterr()
    assert token not in out + err and "MENSAJE-SECRETO" not in out + err


@pytest.mark.parametrize(
    ("url", "marker", "reason"),
    [
        (None, "[tool:resumen_mes;anio=2026;mes=9;fallo=token]", "401"),
        (None, "[tool:resumen_mes;anio=2026;mes=9;fallo=origen]", "403"),
        (None, "[tool:no_existe]", "unknown_tool"),
        ("https://example.com/mcp", "[tool:resumen_mes;anio=2026;mes=9]", "url"),  # ni lo intenta
        ("ftp://127.0.0.1/mcp", "[tool:resumen_mes;anio=2026;mes=9]", "url"),
    ],
)
def test_each_failure_of_the_call_has_its_own_reason(
    mcp: McpApi, served: str, cast: Cast, url: str | None, marker: str, reason: str
) -> None:
    tool = parse_tool_marker(marker)
    assert tool is not None
    with pytest.raises(ToolFailed) as failed:
        call_mcp_tool(url or served, mcp.token(cast.alicia), tool)
    assert str(failed.value) == reason
