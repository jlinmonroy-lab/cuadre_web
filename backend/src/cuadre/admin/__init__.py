"""Administración de la plataforma (SPEC-W-015): cuentas y roles, y base de conocimiento del chatbot.

Las reglas son Python puro (`limits`, `types`, `kb_rules`, `kb_state`, `snapshot`, `search`) y se prueban sin base de datos; `errors`, `models`,
`cursor`, `repository` y `service` hablan con la API, la base y el cliente de agentes. El administrador no ve ningún dato financiero (D3): todo lo
que lee este paquete son metadatos de cuenta, la actividad de categoría `account` y los documentos de la base de conocimiento.
"""
