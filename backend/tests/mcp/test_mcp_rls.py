"""SPEC-W-011 hito 4 · La transacción de una herramienta: solo lectura, con la identidad del `sub` y aislada de las demás personas (D-05, AC-06 y AC-07)."""

import json
from typing import Any

import psycopg.errors
from psycopg import Connection
from psycopg.rows import DictRow

from tests.mcp.conftest import McpApi, valid_summary


class Observer:
    """Un handler que mira desde dentro de la transacción de la herramienta y lo anota."""

    def __init__(self) -> None:
        self.seen: dict[str, Any] = {}

    def __call__(self, conn: Connection[DictRow], params: Any) -> Any:
        row = conn.execute(
            "select current_setting('transaction_read_only') as ro, current_user::text as who, "
            "current_setting('request.jwt.claims') as claims, auth.uid() as uid"
        ).fetchone()
        assert row is not None
        self.seen.update(row)
        self.seen["claims"] = json.loads(row["claims"])
        self.seen["profiles"] = [r["id"] for r in conn.execute("select id from public.profiles").fetchall()]
        self.seen["log_owners"] = {
            r["owner_id"] for r in conn.execute("select owner_id from public.activity_log").fetchall()
        }
        for name, sql in {
            "insert": "insert into public.activity_log (category, action) values ('data', 'forged')",
            "update": "update public.profiles set display_name = 'x' where id = auth.uid()",
            "delete": "delete from public.profiles where id = auth.uid()",
            "function": "select app.log_agent_read('resumen_mes', null, null, 1, true)",
        }.items():
            try:
                with conn.transaction():
                    conn.execute(sql)
                self.seen[name] = "escribió"
            except psycopg.errors.Error as error:
                self.seen[name] = error.sqlstate
        return valid_summary(conn, params)


def test_the_tool_runs_in_a_read_only_transaction_as_authenticated_with_only_the_sub(mcp: McpApi) -> None:
    observer = Observer()
    mcp.serve({"resumen_anio": observer})
    response = mcp.call("resumen_anio", {"anio": 2026}, mcp.token(mcp.cast.alicia))
    assert response.json()["result"]["isError"] is False
    seen = observer.seen
    assert (seen["ro"], seen["who"]) == ("on", "authenticated")
    assert seen["uid"] == mcp.cast.alicia.id
    assert seen["claims"]["sub"] == str(mcp.cast.alicia.id) and seen["claims"]["role"] == "authenticated"
    assert seen["claims"]["aud"] == "authenticated"  # nunca la del token MCP: no se reenvían sus claims (D-05)
    assert "scope" not in seen["claims"] and "conv" not in seen["claims"] and "iss" not in seen["claims"]


def test_nothing_can_be_written_from_inside_the_tool_transaction(mcp: McpApi) -> None:
    observer = Observer()
    mcp.serve({"resumen_anio": observer})
    mcp.call("resumen_anio", {"anio": 2026}, mcp.token(mcp.cast.alicia))
    assert [observer.seen[k] for k in ("insert", "update", "delete", "function")] == ["25006"] * 4


def test_each_person_only_sees_their_own_rows(mcp: McpApi) -> None:
    for person, other in ((mcp.cast.alicia, mcp.cast.beto), (mcp.cast.beto, mcp.cast.alicia)):
        observer = Observer()
        mcp.serve({"resumen_anio": observer})
        mcp.call("resumen_anio", {"anio": 2026}, mcp.token(person))
        assert observer.seen["profiles"] == [person.id]
        assert other.id not in observer.seen["log_owners"] and person.id in observer.seen["log_owners"]


def test_a_failed_tool_leaves_no_trace_in_the_database_besides_the_audit(
    mcp: McpApi, admin: Connection[DictRow]
) -> None:
    def broken(conn: Connection[DictRow], params: Any) -> Any:
        conn.execute("select 1/0")  # deja la transacción abortada

    mcp.serve({"resumen_anio": broken})
    before = admin.execute("select count(*) as n from public.activity_log").fetchone()
    response = mcp.call("resumen_anio", {"anio": 2026}, mcp.token(mcp.cast.alicia))
    assert response.status_code == 200 and response.json()["result"]["structuredContent"]["code"] == "internal"
    after = admin.execute("select count(*) as n from public.activity_log").fetchone()
    assert before is not None and after is not None and after["n"] == before["n"] + 1  # solo la fila de la auditoría
