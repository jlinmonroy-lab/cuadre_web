"""Servidor MCP de solo lectura y token derivado y acotado (SPEC-W-011, ADR-0013).

El servidor es código propio, sin el SDK de MCP ni ningún SDK de modelos (ADR-0012, T-01). `token.py` es puro (emisor y verificador con reloj inyectado);
`config.py` valida la configuración al arrancar. Nada de este paquete usa la service key (T-04).
"""
