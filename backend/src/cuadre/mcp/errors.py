"""Errores del paquete `cuadre.mcp`. Los mensajes nombran la variable o el motivo, nunca el valor (podría ser un secreto o un token)."""


class McpConfigurationError(RuntimeError):
    """La configuración del servidor MCP es incompleta o insegura: la API no arranca."""


class InvalidMcpToken(Exception):
    """El token MCP no es válido. `reason` es un código corto para el registro; nunca se devuelve al cliente (siempre `401`)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason
