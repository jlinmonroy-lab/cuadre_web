"""Configuración del servidor MCP según el entorno (SPEC-W-011 D-04).

| `MCP_PUBLIC_URL` | `MCP_TOKEN_SECRET`        | Resultado                                                                      |
|------------------|---------------------------|--------------------------------------------------------------------------------|
| ausente          | cualquiera                | `None`: el chat funciona como hoy (`mcp_url: null`, sin token)                 |
| presente         | ausente o < 32 bytes      | la API no arranca                                                              |
| presente         | de al menos 32 bytes      | `McpConfig`; `https` salvo en `local`, y la ruta acaba en `/mcp`               |

`MCP_TOKEN_SECRET_PREVIOUS`, si está, también debe tener al menos 32 bytes. Los mensajes nombran la variable, nunca su valor.
"""

from dataclasses import dataclass, field
from urllib.parse import urlsplit

from cuadre.config import Settings
from cuadre.mcp.errors import McpConfigurationError
from cuadre.mcp.token import MIN_SECRET_BYTES


@dataclass(frozen=True)
class McpConfig:
    public_url: str
    secret: str = field(repr=False)
    previous_secret: str | None = field(default=None, repr=False)

    @property
    def secrets(self) -> tuple[str, ...]:
        """Los secretos con los que se verifica: el actual primero, y el anterior mientras dure la rotación."""
        return (self.secret,) if self.previous_secret is None else (self.secret, self.previous_secret)


def get_mcp_config(settings: Settings) -> McpConfig | None:
    if settings.mcp_public_url is None:
        return None
    url = _checked_url(settings.mcp_public_url, allow_plain_http=settings.app_env == "local")
    secret = _checked_secret("MCP_TOKEN_SECRET", settings.mcp_token_secret)
    previous = None
    if settings.mcp_token_secret_previous is not None:
        previous = _checked_secret("MCP_TOKEN_SECRET_PREVIOUS", settings.mcp_token_secret_previous)
    return McpConfig(url, secret, previous)


def _checked_secret(name: str, value: object) -> str:
    secret = getattr(value, "get_secret_value", lambda: None)()
    if secret is None:
        raise McpConfigurationError(f"{name} es obligatoria cuando hay MCP_PUBLIC_URL.")
    if len(secret.encode("utf-8")) < MIN_SECRET_BYTES:
        raise McpConfigurationError(f"{name} debe tener al menos {MIN_SECRET_BYTES} bytes.")
    return str(secret)


def _checked_url(value: str, *, allow_plain_http: bool) -> str:
    try:
        parts = urlsplit(value)
        port = parts.port  # lanza ValueError si no es un número válido
    except ValueError:
        raise McpConfigurationError("MCP_PUBLIC_URL no es una URL válida.") from None
    if parts.scheme not in ("https", "http") or not parts.hostname:
        raise McpConfigurationError("MCP_PUBLIC_URL debe ser una URL http(s) con host.")
    if parts.scheme == "http" and not allow_plain_http:
        raise McpConfigurationError("MCP_PUBLIC_URL debe usar https (http solo se admite con APP_ENV=local).")
    if parts.username is not None or parts.password is not None or parts.query or parts.fragment:
        raise McpConfigurationError("MCP_PUBLIC_URL no puede llevar usuario, contraseña, consulta ni fragmento.")
    path = parts.path.rstrip("/")
    if not path.endswith("/mcp"):
        raise McpConfigurationError("MCP_PUBLIC_URL debe apuntar a la ruta /mcp.")
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname  # IPv6 literal
    return f"{parts.scheme}://{host}{f':{port}' if port is not None else ''}{path}"
