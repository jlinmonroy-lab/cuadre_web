"""Tipos del dominio de la base de conocimiento (SPEC-W-015 §5.1). Inmutables y sin lógica."""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True)
class RawKbDocument:
    """Lo que llega de la API, sin fiarse de nada: cada campo es `object` y un tipo inesperado es un error de campo, no una excepción (D-13)."""

    kind: object = None
    title: object = None
    body: object = None
    publisher: object = None
    url: object = None
    valid_as_of: object = None


@dataclass(frozen=True, slots=True)
class KbValues:
    """El documento validado y normalizado, listo para guardarse: título, organismo y URL recortados; el texto, tal cual."""

    kind: str
    title: str
    body: str
    publisher: str | None
    url: str | None
    valid_as_of: date | None


@dataclass(frozen=True, slots=True)
class FieldError:
    field: str
    message: str


@dataclass(frozen=True, slots=True)
class KbResult:
    """O los valores, o **todos** los errores a la vez (nunca los dos)."""

    values: KbValues | None
    errors: tuple[FieldError, ...]
