"""SPEC-W-011 hito 7 · AC-21 y AC-22: el chat emite un token MCP por turno y lo da al agente con `mcp_url`, y en ningún otro sitio.

La aplicación REAL con la base de datos real y un agente de pruebas que guarda el token que recibe (el simulado solo apunta si lo hubo).
"""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from psycopg import Connection
from psycopg.rows import DictRow

from cuadre.agents import FakeAgentsClient
from cuadre.mcp.config import McpConfig
from cuadre.mcp.token import TOKEN_TTL_SECONDS, verify_token
from cuadre_contracts import ChatRequest, ChatStreamFrame
from tests.agents.support import captured_logs, rendered
from tests.chat.conftest import Api
from tests.clocks import FixedClock

MCP_URL = "http://127.0.0.1:8000/mcp"
SECRET = "secreto-sintetico-del-token-mcp-de-pruebas-0123456789"
NOW = datetime(2026, 11, 16, 9, 0, tzinfo=UTC)  # el reloj de `tests/chat/conftest.py` (10:00 en Madrid)


class TokenAgent(FakeAgentsClient):
    """El agente simulado, pero guardando el token tal cual para poder verificarlo."""

    def __init__(self, *items: str) -> None:
        super().__init__(chat_script=items)
        self.tokens: list[str | None] = []

    def stream_chat(
        self, request: ChatRequest, *, request_id: str, user_token: str | None = None
    ) -> AsyncIterator[ChatStreamFrame]:
        self.tokens.append(user_token)
        return super().stream_chat(request, request_id=request_id, user_token=user_token)


@pytest.fixture
def mcp_on(api: Api) -> Api:
    api.app.state.mcp_config = McpConfig(MCP_URL, SECRET)
    return api


def test_ac21_with_mcp_configured_the_agent_gets_the_url_and_a_token_for_this_person_and_conversation(
    mcp_on: Api,
) -> None:
    agent = mcp_on.use(TokenAgent("answer_with_tool"))
    sent = mcp_on.send(mcp_on.cast.alicia)
    assert sent.status == 200 and sent.terminal.name == "done"
    (call,) = agent.chat_calls
    assert call.request.mcp_url is not None and str(call.request.mcp_url) == MCP_URL and call.had_user_token
    (token,) = agent.tokens
    assert token is not None
    claims = verify_token(token, (SECRET,), NOW)
    assert (claims.user_id, claims.conversation_id) == (mcp_on.cast.alicia.id, sent.conversation_id)
    assert claims.issued_at == NOW and claims.expires_at - claims.issued_at == timedelta(seconds=TOKEN_TTL_SECONDS)
    assert TOKEN_TTL_SECONDS <= 300


def test_ac21_each_turn_gets_a_fresh_token_with_the_time_of_that_turn(mcp_on: Api) -> None:
    agent = mcp_on.use(TokenAgent("answer_length", "answer_length"))
    first = mcp_on.send(mcp_on.cast.alicia)
    later = NOW + timedelta(minutes=10)  # el primer token ya ha caducado: una conversación no vive de un solo token
    mcp_on.app.state.clock = FixedClock(later)
    second = mcp_on.send(mcp_on.cast.alicia, "¿Y el trimestre?", first.conversation_id)
    assert second.conversation_id == first.conversation_id
    one, two = agent.tokens
    assert one is not None and two is not None and one != two
    assert verify_token(two, (SECRET,), later).issued_at == later
    with pytest.raises(Exception):  # noqa: B017 - el de hace diez minutos ya no vale
        verify_token(one, (SECRET,), later)


def test_ac21_the_token_is_not_stored_nor_logged_nor_sent_to_the_browser(
    mcp_on: Api, admin: Connection[DictRow]
) -> None:
    agent = mcp_on.use(TokenAgent("answer_with_tool"))
    with captured_logs("cuadre", "uvicorn", "fastapi") as records:
        sent = mcp_on.send(mcp_on.cast.alicia)
    (token,) = agent.tokens
    assert token is not None
    assert token not in sent.raw and MCP_URL not in sent.raw and "mcp_url" not in sent.raw
    assert token not in rendered(records)
    signature = token.rsplit(".", 1)[-1]  # ni siquiera la firma suelta
    for table, column in (
        ("public.chat_messages", "m"),
        ("public.chat_conversations", "m"),
        ("public.activity_log", "m"),
    ):
        dump = admin.execute(f"select coalesce(string_agg(m::text, ' '), '') as t from {table} {column}").fetchone()  # noqa: S608
        assert dump is not None and token not in dump["t"] and signature not in dump["t"], table
    detail = mcp_on.conversation(mcp_on.cast.alicia, sent.conversation_id)
    assert detail.status_code == 200 and token not in detail.text


@pytest.mark.parametrize("who", ["gina", "adan"])
def test_ac22_a_gestor_or_an_admin_still_gets_403_and_no_token_is_issued(mcp_on: Api, who: str) -> None:
    agent = mcp_on.use(TokenAgent("answer_length"))
    sent = mcp_on.send(mcp_on.cast[who])
    assert sent.status == 403 and sent.problem is not None and sent.problem["code"] == "forbidden"
    assert agent.tokens == [] and list(agent.chat_calls) == []


def test_ac21_without_mcp_configured_the_turn_is_the_same_as_before(api: Api) -> None:
    assert api.app.state.mcp_config is None
    agent = api.use(TokenAgent("answer_length"))
    sent = api.send(api.cast.alicia)
    assert sent.status == 200
    (call,) = agent.chat_calls
    assert call.request.mcp_url is None and call.had_user_token is False and agent.tokens == [None]


def test_ac21_the_token_is_issued_after_reading_the_context(mcp_on: Api, monkeypatch: Any) -> None:
    """El orden de D-12: primero el mensaje guardado y el contexto leído, luego el token y enseguida el flujo."""
    from cuadre.chat import service

    order: list[str] = []
    real_issue = service.issue_token
    real_begin = service.ChatService._begin

    def begin(self: Any, *args: Any) -> Any:
        prepared = real_begin(self, *args)
        order.append("context")
        return prepared

    def issue(*args: Any) -> str:
        order.append("token")
        return real_issue(*args)

    agent = mcp_on.use(TokenAgent("answer_length"))
    original_stream = agent.stream_chat

    def stream(*args: Any, **kwargs: Any) -> Any:
        order.append("stream")
        return original_stream(*args, **kwargs)

    monkeypatch.setattr(service.ChatService, "_begin", begin)
    monkeypatch.setattr(service, "issue_token", issue)
    monkeypatch.setattr(agent, "stream_chat", stream)
    assert mcp_on.send(mcp_on.cast.alicia).status == 200
    assert order == ["context", "token", "stream"]
