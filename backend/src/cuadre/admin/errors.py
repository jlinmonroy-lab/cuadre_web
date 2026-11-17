"""Errores de la administración en `application/problem+json` (SPEC-W-015 §5.3 y D-12). `detail` en español.

Ninguno repite lo que envió la persona (el texto de un documento o el correo que se busca) ni revela más de lo necesario.
"""

from collections.abc import Sequence

from cuadre.admin.limits import MAX_PUBLISHED
from cuadre.admin.types import FieldError
from cuadre.core.errors import ProblemError


def target_not_found() -> ProblemError:
    return ProblemError(404, "target_not_found", "Cuenta no encontrada", "Esa cuenta no existe.")


def cannot_modify_self() -> ProblemError:
    return ProblemError(
        409, "cannot_modify_self", "No puedes modificarte a ti mismo", "No puedes cambiar tu propio rol ni tu estado."
    )


def last_admin() -> ProblemError:
    """Invariante defensivo de la base de datos (D-03): con las reglas actuales ninguna ruta lo alcanza."""
    return ProblemError(
        409, "last_admin", "Falta un administrador", "La plataforma no puede quedarse sin administradores activos."
    )


def kb_not_found() -> ProblemError:
    return ProblemError(404, "kb_not_found", "Documento no encontrado", "Ese documento no existe.")


def kb_wrong_state() -> ProblemError:
    return ProblemError(
        409,
        "kb_wrong_state",
        "El documento no está en el estado adecuado",
        "Esa acción no se puede hacer con el documento en su estado actual.",
    )


def kb_limit_reached() -> ProblemError:
    return ProblemError(
        422,
        "kb_limit_reached",
        "Demasiados documentos publicados",
        f"Ya hay {MAX_PUBLISHED} documentos publicados. Retira alguno antes de publicar otro.",
    )


def invalid_kb_document(errors: Sequence[FieldError]) -> ProblemError:
    return ProblemError(
        422,
        "invalid_kb_document",
        "Documento no válido",
        "Revisa los campos marcados: no se ha guardado nada.",
        extra={"fields": [{"field": e.field, "message": e.message} for e in errors]},
    )


def invalid_cursor() -> ProblemError:
    return ProblemError(422, "invalid_cursor", "Página no válida", "El cursor de la página no es válido.")
