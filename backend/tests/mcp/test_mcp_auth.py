"""SPEC-W-011 hito 4 · Autenticación y autorización de `/mcp`: tokens no válidos, rotación y rol releído en cada llamada (D-02, D-03, AC-02, AC-03 y AC-04)."""

import time
import uuid
from collections.abc import Callable
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from psycopg import Connection
from psycopg.rows import DictRow

from cuadre.mcp.service import McpService
from tests.api.conftest import FakeJwksClient
from tests.mcp.conftest import PREVIOUS, SECRET, McpApi, build_app, valid_summary
from tests.support import Person

PING = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
CALL = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/call",
    "params": {"name": "resumen_anio", "arguments": {"anio": 2026}},
}


class Probe:
    """Un handler que cuenta cuántas veces se ejecuta: con un token no válido o una cuenta que no es `usuario` debe quedarse en cero."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, conn: Connection[DictRow], params: Any) -> Any:
        self.calls += 1
        return valid_summary(conn, params)


def claims(person: Person, **over: Any) -> dict[str, Any]:
    now = int(time.time())
    base: dict[str, Any] = {
        "iss": "cuadre-web", "aud": "cuadre-mcp", "scope": "mcp:read", "sub": str(person.id), "conv": str(uuid.uuid4()),
        "iat": now, "exp": now + 300,
    }  # fmt: skip
    return {k: v for k, v in {**base, **over}.items() if v is not None}


def bad_tokens(mcp: McpApi) -> dict[str, str | None]:
    alicia = mcp.cast.alicia
    ec_key = ec.generate_private_key(ec.SECP256R1())
    return {
        "caducado hace 6 s": mcp.token(alicia, ago=306),
        "caducado hace una hora": mcp.token(alicia, ago=3900),
        "otra audiencia": jwt.encode(claims(alicia, aud="authenticated"), SECRET, algorithm="HS256"),
        "otro scope": jwt.encode(claims(alicia, scope="mcp:write"), SECRET, algorithm="HS256"),
        "otro iss": jwt.encode(claims(alicia, iss="otro"), SECRET, algorithm="HS256"),
        "sin sub": jwt.encode(claims(alicia, sub=None), SECRET, algorithm="HS256"),
        "sub no UUID": jwt.encode(claims(alicia, sub="alicia"), SECRET, algorithm="HS256"),
        "otro secreto": jwt.encode(claims(alicia), "z" * 40, algorithm="HS256"),
        "algoritmo none": jwt.encode(claims(alicia), key=None, algorithm="none"),
        "ES256": jwt.encode(claims(alicia), ec_key, algorithm="ES256"),
        "JWT de Supabase": mcp.signer.token(alicia),
        "basura": "esto.no.es-un-jwt",
        "vacío": "",
    }


def test_every_bad_token_gets_401_and_nothing_is_executed_or_audited(
    mcp: McpApi, audit: Callable[[Person], list[dict[str, Any]]]
) -> None:
    probe = Probe()
    mcp.serve({"resumen_anio": probe})
    for name, token in bad_tokens(mcp).items():
        for body in (PING, CALL):
            response = mcp.post(body, token or None)
            assert response.status_code == 401, name
            assert response.headers["www-authenticate"] == "Bearer", name
            assert response.headers["content-type"].startswith("application/problem+json"), name
            assert response.headers["cache-control"] == "private, no-store", name
            assert response.json()["code"] == "unauthorized", name
            assert not token or token not in response.text, name
    assert probe.calls == 0 and audit(mcp.cast.alicia) == []


def test_without_an_authorization_header_or_without_bearer_it_is_401(mcp: McpApi) -> None:
    token = mcp.token(mcp.cast.alicia)
    assert mcp.post(PING).status_code == 401
    assert mcp.post(PING, headers={"Authorization": f"Basic {token}"}).status_code == 401
    assert mcp.post(PING, headers={"Authorization": token}).status_code == 401
    assert mcp.post(PING, headers={"Authorization": "Bearer"}).status_code == 401
    assert mcp.post(PING, headers={"Authorization": "Bearer "}).status_code == 401


def test_a_token_expired_three_seconds_ago_still_works_and_the_scheme_is_case_insensitive(mcp: McpApi) -> None:
    token = mcp.token(mcp.cast.alicia, ago=303)
    assert mcp.post(PING, headers={"Authorization": f"bearer {token}"}).status_code == 200


def test_the_token_is_never_logged(mcp: McpApi, caplog: pytest.LogCaptureFixture) -> None:
    good = mcp.token(mcp.cast.alicia)
    bad = mcp.token(mcp.cast.alicia, secret="z" * 40)
    with caplog.at_level("DEBUG"):
        mcp.post(PING, good)
        mcp.post(PING, bad)
    assert caplog.records
    # Se mira todo lo que lleva cada registro, también los campos extra (`extra=`) que el formateador JSON volcaría.
    dumped = " ".join(f"{record.getMessage()} {record.__dict__}" for record in caplog.records)
    assert good not in dumped and bad not in dumped and SECRET not in dumped and "z" * 40 not in dumped


def test_a_token_signed_with_the_previous_secret_is_accepted_while_it_is_configured(
    mcp: McpApi, jwks_client: FakeJwksClient
) -> None:
    assert mcp.post(PING, mcp.token(mcp.cast.alicia, secret=PREVIOUS)).status_code == 200
    assert mcp.post(PING, mcp.token(mcp.cast.alicia, secret="u" * 40)).status_code == 401
    with TestClient(build_app(jwks_client, mcp_token_secret_previous=None)) as client:
        response = client.post(
            "/mcp", json=PING, headers={"Authorization": f"Bearer {mcp.token(mcp.cast.alicia, secret=PREVIOUS)}"}
        )
    assert response.status_code == 401


@pytest.mark.parametrize("who", ["gina", "adan"])
def test_a_gestor_and_an_admin_get_403_for_every_method(
    mcp: McpApi, audit: Callable[[Person], list[dict[str, Any]]], who: str
) -> None:
    probe = Probe()
    mcp.serve({"resumen_anio": probe})
    person = mcp.cast[who]
    token = mcp.token(person)
    for body in (
        PING,
        CALL,
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 1, "method": "initialize"},
    ):
        response = mcp.post(body, token)
        assert response.status_code == 403 and response.json()["code"] == "forbidden"
        assert response.headers["cache-control"] == "private, no-store"
    assert probe.calls == 0 and audit(person) == []


def test_a_suspended_account_gets_403(
    mcp: McpApi, admin: Connection[DictRow], audit: Callable[[Person], list[dict[str, Any]]]
) -> None:
    probe = Probe()
    mcp.serve({"resumen_anio": probe})
    token = mcp.token(mcp.cast.alicia)
    assert mcp.post(CALL, token).status_code == 200
    admin.execute("update public.profiles set status = 'suspended' where id = %s", (mcp.cast.alicia.id,))
    before = len(audit(mcp.cast.alicia))
    assert mcp.post(CALL, token).status_code == 403
    assert probe.calls == 1 and len(audit(mcp.cast.alicia)) == before


def test_an_account_demoted_after_the_token_was_issued_gets_403(mcp: McpApi, admin: Connection[DictRow]) -> None:
    token = mcp.token(mcp.cast.beto)
    assert mcp.post(PING, token).status_code == 200
    admin.execute("update public.profiles set role = 'gestor' where id = %s", (mcp.cast.beto.id,))
    assert mcp.post(PING, token).status_code == 403
    admin.execute("update public.profiles set role = 'usuario' where id = %s", (mcp.cast.beto.id,))
    assert (
        mcp.post(PING, token).status_code == 200
    )  # el rol se relee cada vez: al volver a ser `usuario`, vuelve a pasar


def test_a_token_for_someone_without_a_profile_gets_403(
    mcp: McpApi, audit: Callable[[Person], list[dict[str, Any]]]
) -> None:
    ghost = Person("ghost", uuid.uuid4(), "ghost@example.test")
    response = mcp.post(CALL, mcp.token(ghost))
    assert response.status_code == 403
    assert audit(ghost) == []


def test_the_service_is_the_real_one_by_default(mcp: McpApi) -> None:
    assert isinstance(mcp.app.state.mcp_service, McpService)
