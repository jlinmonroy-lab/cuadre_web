"""Errores del paquete `cuadre.mcp`. Los mensajes nombran la variable o el motivo, nunca el valor (podría ser un secreto o un token)."""


class McpConfigurationError(RuntimeError):
    """La configuración del servidor MCP es incompleta o insegura: la API no arranca."""


class InvalidMcpToken(Exception):
    """El token MCP no es válido. `reason` es un código corto para el registro; nunca se devuelve al cliente (siempre `401`)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class ToolFailure(Exception):
    """Error de una herramienta ya mapeado al contrato (`ToolError`): `code` es `invalid_params`, `no_data`, `unauthorized` o `internal`.

    `message` va al modelo, en español y sin repetir los valores recibidos ni datos de la persona.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
