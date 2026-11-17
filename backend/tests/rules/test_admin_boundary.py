"""SPEC-W-015 §5.5 · Las reglas de la administración (`cuadre.admin`) son Python puro y estructuralmente no pueden salirse de ahí.

Sus módulos puros no importan la base de datos, la red, FastAPI, Pydantic ni la configuración, ni el cliente de agentes, y no leen ningún reloj (`today` entra
como parámetro). Solo `service.py` habla con el agente; solo `service.py` y `repository.py` tocan la base de datos.

Cada módulo del paquete tiene que estar declarado aquí, como puro o como no puro: sin esa decisión explícita, un módulo nuevo hace fallar esta prueba en vez
de colarse sin vigilancia.
"""

from tests.rules.paths import SRC, python_files, rel
from tests.rules.test_validators_boundary import clock_calls, forbidden_imports

ADMIN = SRC / "admin"
PURE = {"__init__.py", "limits.py", "types.py", "kb_rules.py", "kb_state.py", "snapshot.py", "search.py"}
IMPURE = {"errors.py", "models.py", "cursor.py", "repository.py", "service.py"}


def pure_files() -> list:
    return [p for p in python_files(ADMIN) if p.name in PURE]


def import_lines(path) -> list[str]:  # type: ignore[no-untyped-def]
    return [line for line in path.read_text(encoding="utf-8").splitlines() if line.startswith(("import ", "from "))]


def test_the_detectors_detect() -> None:
    assert forbidden_imports("from cuadre.db import user_transaction")
    assert forbidden_imports("from cuadre.agents import AgentsClient")
    assert forbidden_imports("from pydantic import BaseModel")
    assert forbidden_imports("import fastapi")
    assert forbidden_imports("import re\nfrom datetime import date\nfrom cuadre.admin.limits import TITLE_MAX") == []
    assert clock_calls("from datetime import date\nx = date.today()")
    assert clock_calls("x = date(2026, 1, 1)") == []


def test_every_module_of_the_package_is_declared_as_pure_or_not() -> None:
    found = {p.name for p in python_files(ADMIN)}
    assert found == PURE | IMPURE, (
        f"módulos sin declarar: {sorted(found - PURE - IMPURE)}; declarados y ausentes: {sorted((PURE | IMPURE) - found)}"
    )
    assert not (PURE & IMPURE)


def test_the_package_exists_and_has_code() -> None:
    assert len(pure_files()) == len(PURE)


def test_the_pure_modules_import_nothing_that_reaches_the_database_the_network_or_the_application() -> None:
    offenders = {rel(p): hits for p in pure_files() if (hits := forbidden_imports(p.read_text(encoding="utf-8")))}
    assert offenders == {}


def test_the_pure_modules_never_read_a_clock() -> None:
    offenders = {rel(p): hits for p in pure_files() if (hits := clock_calls(p.read_text(encoding="utf-8")))}
    assert offenders == {}


def test_only_the_service_talks_to_the_agent_and_only_the_service_and_the_repository_to_the_database() -> None:
    for path in python_files(ADMIN):
        imports = import_lines(path)
        if path.name != "service.py":
            assert not [line for line in imports if "cuadre.agents" in line], rel(path)
        if path.name not in {"service.py", "repository.py"}:
            assert not [line for line in imports if "psycopg" in line or "cuadre.db" in line], rel(path)


def test_the_package_never_names_the_service_key() -> None:
    for path in python_files(ADMIN):
        text = path.read_text(encoding="utf-8").lower()
        assert (
            "service_role" not in text and "service_transaction" not in text and "database_service_url" not in text
        ), rel(path)
