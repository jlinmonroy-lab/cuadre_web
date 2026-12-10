"""Máquina de estados de un documento de la base de conocimiento (SPEC-W-015 §5.1, D-04). Python puro.

    draft ──publicar──▶ published ──retirar──▶ retired
      │  ◀─guardar─┘          │                    │
      └─descartar─▶ (borrado) └────nueva versión───┴──▶ un borrador nuevo (versión + 1)

La base de datos la repite (funciones `app.kb_*`, triggers e índices); esto la dice en un solo sitio para la API y para la pantalla.
"""

from typing import Literal

Action = Literal["save", "discard", "publish", "retire", "new_version"]

# Para cada acción, los estados desde los que se puede hacer.
_ALLOWED: dict[str, frozenset[str]] = {
    "save": frozenset({"draft"}),
    "discard": frozenset({"draft"}),
    "publish": frozenset({"draft"}),
    "retire": frozenset({"published"}),
    "new_version": frozenset({"published", "retired"}),
}


def can(action: str, status: str) -> bool:
    """¿Se puede hacer `action` sobre un documento en `status`? Cualquier acción o estado desconocido es que no."""
    return status in _ALLOWED.get(action, frozenset())


def available_actions(status: str) -> tuple[str, ...]:
    """Las acciones posibles desde `status`, en un orden estable (el de los botones de la pantalla)."""
    return tuple(action for action in ("save", "publish", "discard", "retire", "new_version") if can(action, status))


def status_after(action: str, status: str) -> str | None:
    """El estado del documento tras la acción, `None` si desaparece (descartar) o `status` si no cambia (nueva versión: el origen queda como está).

    Lanza `ValueError` si la acción no se puede hacer desde ese estado: es un error de programación, no una petición mal hecha.
    """
    if not can(action, status):
        raise ValueError(f"{action} no se puede hacer desde {status}")
    return {"save": "draft", "discard": None, "publish": "published", "retire": "retired", "new_version": status}[
        action
    ]


def sync_status(revision: int, synced_revision: int) -> Literal["synced", "pending"]:
    """`synced` si el agente tiene la última revisión; `pending` si hay una publicación o retirada que aún no ha llegado."""
    return "synced" if synced_revision >= revision else "pending"
