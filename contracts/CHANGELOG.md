# Changelog de los contratos

Versionado semántico. Dentro de una versión mayor solo se añaden campos opcionales (los receptores ignoran los
que no conocen). Un cambio incompatible crea un directorio nuevo (`v2/`) y avisa a cuadre-agents antes de fusionarse.

## Sin cambio de versión · 2026-12-09

**C3 · El servidor MCP de solo lectura está implementado** (SPEC-W-011, ADR-0013): `POST /mcp` de cuadre-web, JSON-RPC propio sin sesión ni SSE, con `Authorization: Bearer <X-User-Token>`.
No cambia ningún esquema ni `tools.json`, así que la versión sigue siendo la 1.2.0 y cuadre-agents no necesita una nueva. Lo que el contrato dejaba abierto y ahora está fijado:

- **Versiones de protocolo** que acepta `initialize`: `2025-06-18` y `2025-03-26` (si se pide otra, responde `2025-06-18`). Probado con el cliente oficial `mcp` 2.3.0.
- **Errores:** `invalid_params`, `no_data` e `internal` llegan como resultado con `isError: true` (en `content` y `structuredContent`); un token no válido o caducado es `401` y una cuenta que no es de `usuario` activo, `403`.
- **`no_data`:** solo cuando el periodo pedido de `resumen_mes`, `resumen_anio` o `gastos_por_categoria` no tiene ningún documento. Un trimestre sin actividad de `borrador_trimestre` es un borrador con resultado `cero`; una búsqueda sin coincidencias de `buscar_facturas`, una lista vacía con totales a cero.
- **`resultado_cents`** de `borrador_trimestre` es el importe absoluto y `resultado_tipo` su signo; `cero` va siempre con importe 0.
- **`buscar_facturas`:** `totales_emitidas` y `totales_gastos` son `null` si el `tipo` o un filtro que solo vale para facturas (`ambito`, `estado_cobro`) excluyen esa clase, y ceros si entra y no hay coincidencias; el texto de `cliente` se busca literal y sin distinguir mayúsculas; `retencion_cents` de un gasto es la retención que lleva guardada.
- Los ejemplos de `examples/mcp/` (uno por herramienta) no cambian.

## [1.2.0] · 2026-11-17

Compatible hacia atrás para quien envía; **cuadre-agents debe implementar `PUT /v1/knowledge`** (hasta entonces la web solo usa su cliente simulado).

- **C4 · Base de conocimiento del chatbot** (SPEC-W-015, RF-019, ADR-0017): `PUT {AGENTS_BASE_URL}/v1/knowledge` con la instantánea
  completa de los documentos publicados (`revision` y `documents[]` con `id`, `version`, `kind`, `title`, `publisher`, `url`,
  `valid_as_of` y `body`). Es un **reemplazo total** (una instantánea vacía vacía la base del agente) e idempotente por `revision`.
  Responde `{revision, documents}` y la web comprueba que ambos coinciden con lo enviado. Esquemas nuevos: `knowledge_request` y
  `knowledge_response`; el error reutiliza `agent_error`. Sin cambios en C1, C2 ni C3 más allá de `x-contract-version`.
- **Revisión atrasada:** si llega una `revision` **menor** que la ya aplicada, el agente no la aplica y responde **409** con un
  `AgentError` (`invalid_request`): otra sincronización más reciente la ha superado. No se añade ningún valor al enum.
- **El agente no registra** el texto, los títulos ni las URLs de los documentos en trazas.
- **Ejemplos de C4:** `examples/knowledge/` (instantánea con una fuente oficial y una ayuda de la app, instantánea vacía,
  400 `invalid_snapshot` y 409 `stale_revision`).

## [1.1.0] · 2026-11-16

Compatible hacia atrás para quien envía; **cuadre-agents debe aceptar la petición sin `X-User-Token` cuando `mcp_url` es `null`**.

- **C2 · `X-User-Token` condicional** (SPEC-W-004, P-01): obligatorio solo si `mcp_url` no es `null`. Sin herramientas de datos
  no hay token (el emisor llega con SPEC-W-011). Sin cambios en los modelos ni en los esquemas más allá de `x-contract-version`.
- **Ejemplos de C2:** `abstention_no_source.sse`, `abstention_out_of_scope.sse` (`referral: null`), `answer_length.sse`
  (`finish_reason: length`), `error_tool.sse` (`tool_error`) y `chat_no_tools.request.json` (`mcp_url: null`, con historial).

## [1.0.0] · 2026-11-03

Primera versión.

- **C1 · Lectura de facturas** (`agents-api/v1`): `POST /v1/extract` → `ExtractedInvoice`.
- **C2 · Chatbot** (`agents-api/v1`): `POST /v1/chat` con respuesta SSE (`token`, `citation`, `tool_call`,
  `abstention`, `usage`, `done`, `error`).
- **C3 · Herramientas MCP de solo lectura** (`mcp/v1`): `buscar_facturas`, `resumen_mes`, `resumen_anio`,
  `borrador_trimestre`, `gastos_por_categoria`.
- Decisión D4: el servicio de agentes recibe un token derivado y acotado (`aud=cuadre-mcp`, `scope=mcp:read`,
  ≤ 5 min), no el JWT de Supabase del usuario.

