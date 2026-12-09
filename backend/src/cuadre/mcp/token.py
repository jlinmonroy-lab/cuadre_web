"""Token MCP derivado y acotado (SPEC-W-011 D-02 y D-03, ADR-0013). Código puro: el reloj y los secretos entran como parámetros.

La web emite un token por turno de chat y el agente lo presenta como `Authorization: Bearer`. Es un JWT HS256 con `iss=cuadre-web`, `aud=cuadre-mcp`,
`scope=mcp:read`, `sub` (la persona), `conv` (la conversación), `iat` y `exp = iat + 300 s`. Nunca lleva el rol: el servidor lo relee de la base de datos
en cada llamada (D-03). La verificación es estricta y propia; el verificador de Supabase no se toca ni sirve aquí.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import jwt

from cuadre.mcp.errors import InvalidMcpToken

ISSUER = "cuadre-web"
AUDIENCE = "cuadre-mcp"
SCOPE = "mcp:read"
ALGORITHM = "HS256"
TOKEN_TTL_SECONDS = 300
LEEWAY_SECONDS = 5
MAX_TOKEN_LENGTH = 2048
MIN_SECRET_BYTES = 32
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_REQUIRED = ["iss", "aud", "scope", "sub", "conv", "iat", "exp"]


@dataclass(frozen=True)
class McpClaims:
    user_id: UUID
    conversation_id: UUID
    issued_at: datetime
    expires_at: datetime


def issue_token(secret: str, user_id: UUID, conversation_id: UUID, now: datetime) -> str:
    """Emite el token de un turno. `now` es un instante con zona horaria; `exp` es siempre `iat + 300 s`."""
    if len(secret.encode("utf-8")) < MIN_SECRET_BYTES:
        raise ValueError("el secreto del token MCP debe tener al menos 32 bytes")
    if now.tzinfo is None:
        raise ValueError("`now` debe llevar zona horaria")
    issued = int(now.astimezone(UTC).timestamp())
    claims = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "scope": SCOPE,
        "sub": str(user_id),
        "conv": str(conversation_id),
        "iat": issued,
        "exp": issued + TOKEN_TTL_SECONDS,
    }
    return jwt.encode(claims, secret, algorithm=ALGORITHM)


def verify_token(token: str, secrets: tuple[str, ...], now: datetime) -> McpClaims:
    """Verifica el token con el secreto actual y, si lo hay, el anterior. Lanza `InvalidMcpToken` (con un motivo para el registro) si algo falla."""
    if not isinstance(token, str) or not token or len(token) > MAX_TOKEN_LENGTH:
        raise InvalidMcpToken("malformed")
    if not secrets:
        raise InvalidMcpToken("no_secret")
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError:
        raise InvalidMcpToken("malformed") from None
    if header.get("alg") != ALGORITHM:
        raise InvalidMcpToken("algorithm")

    payload: dict[str, Any] | None = None
    for secret in secrets:
        try:
            payload = jwt.decode(
                token,
                secret,
                algorithms=[ALGORITHM],
                options={
                    "require": _REQUIRED,
                    "verify_signature": True,
                    "verify_exp": False,
                    "verify_iat": False,
                    "verify_nbf": False,
                    "verify_aud": False,
                    "verify_iss": False,
                    "verify_sub": False,
                    "verify_jti": False,
                },
            )
            break
        except jwt.InvalidSignatureError:
            continue
        except jwt.PyJWTError:
            raise InvalidMcpToken("malformed") from None
    if payload is None:
        raise InvalidMcpToken("signature")

    if payload["iss"] != ISSUER:
        raise InvalidMcpToken("issuer")
    if payload["aud"] != AUDIENCE:
        raise InvalidMcpToken("audience")
    if payload["scope"] != SCOPE:
        raise InvalidMcpToken("scope")
    user_id = _uuid(payload["sub"], "subject")
    conversation_id = _uuid(payload["conv"], "conversation")
    issued, expires = payload["iat"], payload["exp"]
    if any(isinstance(v, bool) or not isinstance(v, int) for v in (issued, expires)):
        raise InvalidMcpToken("time")
    if expires - issued > TOKEN_TTL_SECONDS or expires <= issued:
        raise InvalidMcpToken("lifetime")

    instant = now.astimezone(UTC)
    if instant > _at(expires) + timedelta(seconds=LEEWAY_SECONDS):
        raise InvalidMcpToken("expired")
    if _at(issued) > instant + timedelta(seconds=LEEWAY_SECONDS):
        raise InvalidMcpToken("not_yet_valid")
    return McpClaims(user_id, conversation_id, _at(issued), _at(expires))


def _uuid(value: object, reason: str) -> UUID:
    if not isinstance(value, str):
        raise InvalidMcpToken(reason)
    try:
        parsed = UUID(value)
    except ValueError:
        raise InvalidMcpToken(reason) from None
    if str(parsed) != value.lower():
        raise InvalidMcpToken(reason)
    return parsed


def _at(seconds: int) -> datetime:
    return _EPOCH + timedelta(seconds=seconds)
