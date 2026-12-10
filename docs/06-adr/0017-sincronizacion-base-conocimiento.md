# ADR-0017 · Sincronización de la base de conocimiento con el agente (contrato C4)

- **Estado:** Aceptado
- **Fecha:** 2026-11-17
- **Concreta:** ADR-0012 (frontera web ↔ agentes) y ADR-0005 (el administrador mantiene la base de conocimiento). No los edita: ambos siguen vigentes.

## Contexto

El administrador mantiene en cuadre-web los documentos que consulta el chatbot (ayuda de la app y fuentes oficiales; RF-019, SPEC-W-015). El
agente vive en otro repositorio y, por ADR-0012, **no tiene acceso a la base de datos de la web**; la web, a su vez, no indexa ni llama a modelos.
Hace falta un camino de un solo sentido para que lo publicado llegue al agente, que no ponga en riesgo la publicación si el agente está caído, y
que no escriba el contenido en ningún registro. Solo el administrador ve y edita esos textos: no son datos de ninguna persona, pero tampoco hay
motivo para repartirlos.

## Decisión

- **Contrato C4:** `PUT {AGENTS_BASE_URL}/v1/knowledge` con la **instantánea completa de lo publicado** (`revision` y `documents[]`). Es un
  **reemplazo total**: una instantánea vacía vacía la base del agente. Se versiona con el resto de contratos (1.2.0, solo campos opcionales en 1.x).
- **`revision` monótona.** La web la incrementa en la misma transacción que publica o retira. El agente repite sin cambios la misma revisión
  (idempotente, así que el reintento de red es seguro) y **no aplica una revisión menor que la ya aplicada**: responde `409` (`AgentError`,
  `invalid_request`). Es el caso de dos sincronizaciones solapadas que llegan en orden inverso; sin esta regla el agente se quedaría con la
  versión vieja mientras la web cree estar al día.
- **La respuesta es dato no confiable.** El agente devuelve `{revision, documents}` y la web exige que repitan lo enviado
  (`check_ack`): cualquier otra cosa es `agents_invalid_response` y no se da nada por sincronizado.
- **Sincronizar no es publicar.** La publicación se confirma en la base primero; después, **dentro de la misma petición** (ADR-0016: sin trabajo
  tras la respuesta), se intenta enviar. Si falla, la publicación se mantiene y `kb_sync` guarda la revisión pendiente y el código del fallo
  (`agents_unavailable`, `agents_rejected` o `agents_invalid_response`); el administrador la ve como «Pendiente de sincronizar» y puede reintentar.
  Un `409` no cuenta como fallo: otra sincronización más reciente la superó.
- **Estado en `kb_sync`** (una fila): `revision` (la última publicada), `synced_revision`, `synced_at` y `last_error_code`.
- **Sin contenido en los registros.** Ni la web ni el agente escriben el texto, los títulos ni las URLs de los documentos en trazas; la
  auditoría de la web (`activity_log`) lleva solo `{document_key, version, kind}`.
- **Tope:** como mucho 200 documentos publicados y 50.000 caracteres cada uno, de modo que una instantánea cabe siempre en una petición.

## Alternativas descartadas

- **Un envío por documento** (alta, baja y cambio por separado). Más pequeño, pero obliga a reconciliar estados parciales y el orden de entrega;
  con el reemplazo total la web y el agente siempre pueden volver a coincidir con un solo `PUT`.
- **Que el agente lea la base de datos de la web, o la consulte por el MCP (C3).** Rompe ADR-0012 (el agente no ve la base) y mezclaría contenido
  del administrador con las herramientas de datos de la persona (ADR-0013), pensadas solo para el rol `usuario`.
- **Un almacén de archivos compartido** donde la web deja los documentos. Añade una credencial más, un segundo sitio donde guardar contenido y
  no resuelve el orden ni la confirmación.
- **Revertir la publicación si el agente falla.** Acopla la edición de la base de conocimiento a la disponibilidad de otro servicio y deja al
  administrador sin poder trabajar cuando el agente está caído.

## Consecuencias

- **cuadre-agents debe implementar `PUT /v1/knowledge`** con la regla del `409`; mientras tanto la web solo funciona con su cliente simulado
  (`FakeAgentsClient`, que se porta como el agente real, incluida la revisión atrasada). Anotado en `contracts/CHANGELOG.md` (1.2.0).
- Una publicación puede quedar un tiempo sin llegar al agente: la pantalla lo dice. El chatbot citará lo último que el agente aplicó.
- Si la base creciera más allá de 200 documentos o 50.000 caracteres por documento, habría que pasar a un envío por partes (contrato 2.0).
- El texto es del administrador y se envía tal cual al agente: la pantalla avisa de no pegar datos personales ni de clientes.
