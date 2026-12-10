"""Cursor opaco de la lista de cuentas (SPEC-W-015 D-01).

Es la posición de la última cuenta entregada en el orden de la lista (`created_at`, `id`, de más reciente a más antigua): base64url de un JSON
`{"c": creación, "i": id}`. Se lee con rigor (forma, tipos y formato exactos) y cualquier otra cosa es `invalid_cursor`. No lleva firma: un cursor
fabricado solo mueve una ventana sobre metadatos que el administrador ya puede leer entera.
"""

import base64
import json
import re
from datetime import UTC, datetime
from uuid import UUID

from cuadre.admin import errors

Position = tuple[datetime, UUID]

_ALPHABET = re.compile(r"[A-Za-z0-9_-]{1,200}")


def encode(position: Position) -> str:
    created, account_id = position
    payload = {"c": created.astimezone(UTC).isoformat(), "i": str(account_id)}
    raw = json.dumps(payload, separators=(",", ":")).encode("ascii")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode(text: str) -> Position:
    try:
        if _ALPHABET.fullmatch(text) is None:
            raise ValueError
        payload = json.loads(base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)))
        if not isinstance(payload, dict) or set(payload) != {"c", "i"}:
            raise ValueError
        raw_created, raw_id = payload["c"], payload["i"]
        if not all(isinstance(v, str) for v in (raw_created, raw_id)):
            raise ValueError
        created = datetime.fromisoformat(raw_created)
        account_id = UUID(raw_id)
        if created.tzinfo is None or str(account_id) != raw_id:
            raise ValueError
        return created, account_id
    except (ValueError, TypeError, UnicodeError):
        raise errors.invalid_cursor() from None
