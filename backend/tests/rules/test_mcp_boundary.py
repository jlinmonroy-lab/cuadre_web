"""SPEC-W-011 §5.5 · Las reglas del servidor MCP (`cuadre.mcp`) son código propio y estructuralmente no se salen de su sitio.

Sus módulos puros no importan la base de datos, la red, FastAPI, Pydantic ni la configuración, ni el cliente de agentes, y no leen ningún reloj (`now` entra como
parámetro). Ningún módulo usa el SDK de MCP ni un SDK de modelos (ADR-0012, T-01) ni nombra la service key (T-04). El emisor del token no vive en `cuadre.agents`
y `cuadre.agents` no lo importa (ADR-0013: el agente solo recibe el token).

Cada módulo del paquete tiene que estar declarado aquí, como puro o como no puro: sin esa decisión explícita, un módulo nuevo hace fallar esta prueba en vez
de colarse sin vigilancia. Los módulos de los hitos siguientes (`protocol`, `adapters`, `repository`, `service`) se declaran cuando existan.
"""

from tests.rules.paths import SRC, python_files, rel
from tests.rules.test_admin_boundary import import_lines
from tests.rules.test_validators_boundary import clock_calls, forbidden_imports

MCP = SRC / "mcp"
PURE = {"__init__.py", "errors.py", "token.py"}
IMPURE = {"config.py"}
MODEL_SDKS = ("anthropic", "openai", "mcp", "google.generativeai", "cohere", "mistralai", "langchain", "litellm")


def mcp_files() -> list:
    return list(python_files(MCP))


def test_every_module_of_the_package_is_declared_as_pure_or_not() -> None:
    found = {p.name for p in mcp_files()}
    assert found == PURE | IMPURE, (
        f"módulos sin declarar: {sorted(found - PURE - IMPURE)}; declarados y ausentes: {sorted((PURE | IMPURE) - found)}"
    )
    assert not (PURE & IMPURE)


def test_the_pure_modules_import_nothing_that_reaches_the_database_the_network_or_the_application() -> None:
    # `token.py` es puro (sin entrada/salida) pero firma con PyJWT, que la lista general de módulos puros veta: es la única excepción y no se amplía.
    offenders = {}
    for p in mcp_files():
        if p.name in PURE:
            hits = [
                m for m in forbidden_imports(p.read_text(encoding="utf-8")) if not (p.name == "token.py" and m == "jwt")
            ]
            if hits:
                offenders[rel(p)] = hits
    assert offenders == {}


def test_the_pure_modules_never_read_a_clock() -> None:
    offenders = {
        rel(p): hits for p in mcp_files() if p.name in PURE and (hits := clock_calls(p.read_text(encoding="utf-8")))
    }
    assert offenders == {}


def test_the_token_module_only_needs_the_standard_library_pyjwt_and_its_own_errors() -> None:
    allowed = ("import jwt", "from dataclasses", "from datetime", "from typing", "from uuid", "from cuadre.mcp.errors")
    offenders = [line for line in import_lines(MCP / "token.py") if not line.startswith(allowed)]
    assert offenders == []


def test_no_module_uses_the_mcp_sdk_or_a_model_sdk() -> None:
    for path in mcp_files():
        for line in import_lines(path):
            module = line.split()[1]
            assert not any(module == sdk or module.startswith(sdk + ".") for sdk in MODEL_SDKS), f"{rel(path)}: {line}"


def test_only_the_service_and_the_repository_would_touch_the_database() -> None:
    for path in mcp_files():
        if path.name not in {"service.py", "repository.py"}:
            assert not [line for line in import_lines(path) if "psycopg" in line or "cuadre.db" in line], rel(path)


def test_the_package_never_names_the_service_key() -> None:
    for path in mcp_files():
        text = path.read_text(encoding="utf-8").lower()
        assert (
            "service_role" not in text and "service_transaction" not in text and "database_service_url" not in text
        ), rel(path)


def test_the_token_is_issued_outside_the_agents_package() -> None:
    for path in python_files(SRC / "agents"):
        text = path.read_text(encoding="utf-8")
        assert "issue_token" not in text and "cuadre.mcp" not in text, rel(path)
