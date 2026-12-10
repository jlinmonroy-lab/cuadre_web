---
tipo: spec
id: SPEC-W-011
titulo: Servidor MCP de solo lectura y token acotado
estado: hecha
prioridad: must
riesgo: medio
historias: [US-002]
requisitos: [RF-016]
nfr: [NFR-06, NFR-11]
restricciones: [RES-01, RES-02, RES-05, RES-06, RES-07]
adr: [0003, 0005, 0011, 0012, 0013, 0015, 0016]
depende_de: [SPEC-W-004, SPEC-W-007, SPEC-W-008, SPEC-W-009, SPEC-W-012, SPEC-W-013]
bloquea: [SPEC-W-016]
fecha: 2026-12-09
---

# SPEC-W-011 · Servidor MCP de solo lectura y token acotado

> La web **emite un token derivado de 5 minutos por turno de chat** y **sirve un servidor MCP de solo lectura** (`POST /mcp`, JSON-RPC sin sesión, dentro del propio FastAPI) con las **cinco herramientas del contrato C3** (`buscar_facturas`, `resumen_mes`, `resumen_anio`, `borrador_trimestre`, `gastos_por_categoria`). El agente de `cuadre-agents` las llama con ese token; la web ejecuta cada una en una **transacción `READ ONLY` con la identidad de la persona** (la RLS decide), relee su rol y su estado en cada llamada, **audita** cada lectura sin guardar lo devuelto y entrega **cifras ya calculadas** por las mismas reglas que las pantallas. Solo el rol `usuario` recibe herramientas. Sin esta spec el chatbot sigue sin poder responder con los datos de la persona (US-002).

## 1. Contexto

**Situación de partida.**
- El chat (W-004, `hecha`) envía `mcp_url: null` y nunca un token (`backend/src/cuadre/chat/rules.py`, `build_request`; `chat/service.py`, la llamada a `stream_chat` sin `user_token`). El contrato C2 1.1.0 ya prevé `X-User-Token` solo si `mcp_url` no es nulo, y `AgentsClient.stream_chat(request, *, request_id, user_token=None)` con `check_user_token` ya lo exige en pareja. El servidor de agentes de E2E exige hoy lo contrario (`mcp_url` nulo y sin `X-User-Token`).
- El contrato C3 existe (`contracts/mcp/v1/`, `contracts/python/cuadre_contracts/mcp_tools.py`, `TOOLS`): cinco herramientas, importes `*_cents` enteros, `moneda: EUR`, `as_of`, `ambito` `nacional`, `ue`, `fuera_ue`, errores `invalid_params`, `no_data`, `unauthorized`, `internal`, como mucho 50 filas y fechas de `Europe/Madrid`. Solo hay un ejemplo de los cinco en `contracts/examples/mcp/`.
- ADR-0013 fija el diseño: MCP en el propio FastAPI, JWT propio firmado con `MCP_TOKEN_SECRET` (ya reservado en `.env.example`), `iss=cuadre-web`, `aud=cuadre-mcp`, `scope=mcp:read`, `sub`, `conv`, `exp` ≤ 5 min, emitido por la web en cada petición de chat y reenviado por el agente como `Authorization: Bearer`; transacción `READ ONLY` con `SET LOCAL ROLE authenticated`; solo el rol `usuario`; auditoría sin el contenido devuelto. ADR-0016: sin estado y sin trabajo tras la respuesta. ADR-0015: la base de datos se llama con `run_in_threadpool`.
- Ya existen las piezas de datos: `QuarterService.modelo_303` y `modelo_130` (W-008, W-009), `MonthlyClosingService` (W-012), `reports` (W-013), `invoicing.repository.list_invoices` y `ExpenseService.list` (W-007, W-003), `clients/scope.py` (`to_mcp_scope`, sin usar todavía) y `db/session.py` `user_transaction`, que solo necesita el `sub` de la persona.

**Qué falta.**
1. Nada de `backend/src/cuadre/mcp/`, `backend/tests/mcp/` ni una guarda de frontera.
2. `user_transaction` no tiene variante `READ ONLY`.
3. Un emisor y un verificador del token (el verificador de Supabase solo admite ES256 y RS256 y no puede reutilizarse) y los ajustes `MCP_*` en `Settings`.
4. **Lecturas que hoy no existen:** `buscar_facturas` pide rango de fechas, texto de cliente, estado de cobro, facturas y gastos juntos y totales sobre todas las coincidencias; `gastos_por_categoria` pide base, IVA y total por categoría y por mes, trimestre o año (hoy `CategoryTotal` solo da gasto y número); `resumen_anio` pide `por_cliente` de todo el año (hoy solo hay por mes).
5. **Desajustes entre el contrato y lo que produce el backend**, que resuelve un único módulo de adaptadores: `estado` `cerrado` y `en_curso` frente a `closed`, `in_progress` y `pending`; `borrador_trimestre` con `casillas`, `facturas` y `resultado_tipo` frente a `boxes`, `items` y `result_kind`; `resultado_cents` en valor absoluto frente a un resultado con signo; `plazo_presentacion`, `aviso`, `orientativo`, `as_of` y `moneda`, que no existen en los modelos; `numero` y `contraparte` de cada documento.
6. Los servicios abren su propia transacción: el MCP necesita ejecutarlos dentro de **la suya**, de solo lectura.
7. Una transacción `READ ONLY` no puede escribir, y `private.log_activity` solo lo ejecuta `service_role` y `app.log_gestor_read` rechaza al rol `usuario`: la auditoría que exige ADR-0013 necesita una función nueva y una transacción corta aparte.
8. El chat no emite el token ni envía `mcp_url`; el servidor de agentes de E2E no admite ninguno de los dos.

**Decisiones de la persona (2026-12-09).** Transporte: **JSON-RPC propio dentro de FastAPI**, sin el SDK `mcp` (D-01). Auditoría: **falla cerrado** (D-10). E2E: **el servidor de agentes de E2E llama de verdad a `/mcp`** con el token recibido (D-13). El resto de decisiones de la tabla están pendientes de visto bueno antes del hito 2.

**Decisiones vigentes** (no se reabren): ADR-0013 (token derivado, solo `usuario`, `READ ONLY`, auditoría), ADR-0012 (el token del agente es derivado y acotado, nunca la service key ni el JWT de Supabase; la respuesta del agente es dato no confiable; los tokens no se escriben en registros), ADR-0005 (el rol sale de `profiles.role`, nunca de claims), ADR-0016 (sin estado), CONF-001 (a) y D3 (el gestor y el administrador no reciben herramientas de datos), RES-01 (el modelo nunca suma ni calcula impuestos), RES-02 (sin `float`).

**Decisiones que propone esta spec** (la persona las confirma o corrige antes del hito 2):

| ID | Decisión | Alternativa y coste |
|---|---|---|
| D-01 | **JSON-RPC propio, sin estado** *(decidida)*: `POST /mcp` con `initialize`, `notifications/initialized` (202 sin cuerpo), `ping`, `tools/list` y `tools/call`; respuestas JSON, nunca SSE; sin `Mcp-Session-Id`; sin lotes; `GET` y `DELETE` dan 405; el cuerpo, `application/json` y como mucho 64 KB. Se prueba con un cliente MCP de pruebas que sigue el protocolo, no solo con peticiones a mano | El SDK `mcp` en modo sin estado: menos código de protocolo, pero una dependencia con muchas transitivas (hay que comprobar que ninguna choque con `test_no_llm_sdk`), una sub-aplicación que escapa de la guarda de `operation_id` y un comportamiento en Vercel sin verificar |
| D-02 | **Token** *(decidida)*: JWT HS256 firmado con `MCP_TOKEN_SECRET` (al menos 32 bytes), claims `iss=cuadre-web`, `aud=cuadre-mcp`, `scope=mcp:read`, `sub` (el id de la persona), `conv` (la conversación), `iat` y `exp = iat + 300 s`; holgura de reloj de 5 s al verificar. Lo emite `ChatService` una vez por turno; `conv` se registra en la auditoría y **no** se comprueba contra la base de datos; `MCP_TOKEN_SECRET_PREVIOUS`, opcional, permite rotar el secreto sin cortar los turnos en vuelo | ES256 con par de claves: el agente no necesita verificar nada (solo presenta el token) y una clave simétrica es suficiente; 5 min exactos es el máximo de ADR-0013 y un turno largo no debe quedarse sin herramientas a mitad (P-01) |
| D-03 | **Verificación estricta** *(decidida)* en un módulo propio (el de Supabase queda intacto): solo HS256 (rechaza `none`, ES256, RS256 y el JWT de Supabase), `iss`, `aud` y `scope` exactos, `sub` UUID y `exp` vigente. **El rol y el estado se releen de la base de datos en cada llamada** (`private.app_role()`, que da nulo a una cuenta suspendida): solo `usuario` activo; una cuenta degradada o suspendida con un token aún vivo no obtiene datos | Confiar en el rol que llevaba el token al emitirlo: deja una ventana de hasta 5 minutos tras una suspensión |
| D-04 | **Configuración** *(decidida)*: `MCP_PUBLIC_URL` (la URL pública de `/mcp`; `https` fuera de local), `MCP_TOKEN_SECRET` y `MCP_TOKEN_SECRET_PREVIOUS`. Sin `MCP_PUBLIC_URL` y secreto el chat funciona como hoy (`mcp_url: null`, sin token); con la URL y sin secreto de al menos 32 bytes la aplicación no arranca. `.env.example` y `npm run env:local` lo recogen | Una URL calculada de la petición entrante: detrás de un proxy o de Vercel no es fiable |
| D-05 | **Transacción de solo lectura** *(decidida)*: `user_transaction(pool, user_id, claims=None, *, read_only=False)` ejecuta `SET TRANSACTION READ ONLY` antes de cualquier consulta. Solo `sub` y `role` llegan a la base de datos: **no se reenvían las claims del token MCP** (`user_transaction` las fusiona y `aud=cuadre-mcp` pisaría `authenticated`). Todo el trabajo de una herramienta va en una sola transacción | Una conexión con un rol de solo lectura distinto: otro rol y otras políticas que mantener, y la RLS ya identifica a la persona |
| D-06 | **Sin duplicar reglas fiscales ni contables** *(decidida)*: la capa MCP llama a las reglas puras y a los repositorios existentes dentro de su transacción y **adapta** la salida en `cuadre/mcp/adapters.py` (puro, con reloj inyectado). Los servicios que hoy abren su propia transacción ganan una variante que recibe la conexión (`*_on(conn, ...)`), sin cambiar su comportamiento ni sus rutas. Lo que no existe se escribe como lectura nueva (`cuadre/mcp/repository.py`, SQL explícito) | Llamar a las rutas HTTP desde dentro: dobles permisos, dobles transacciones y la respuesta de una pantalla (con IBAN, domicilios) como entrada |
| D-07 | **Límites** *(decidida)*: como mucho 50 filas por llamada (`limite` entre 1 y 50, por defecto 20), `truncado` si hay más coincidencias y totales siempre sobre **todas**; los topes de documentos ya existentes (`QUARTER_MAX_DOCUMENTS`, `YEAR_MAX_DOCUMENTS`, `CLOSING_MAX_DOCUMENTS`) se traducen a `invalid_params` con un texto en español; cada respuesta cabe de sobra en el contexto de un modelo | Paginar con cursor: el modelo no debe recorrer páginas ni sumarlas (RES-01) |
| D-08 | **Mapeos al contrato** *(decidida)*, todos en `adapters.py`: ámbito con `to_mcp_scope`; `estado` de un mes: `closed` es `cerrado`, `in_progress` y `pending` son `en_curso`; `resultado_cents` en valor absoluto y `resultado_tipo`: `a_ingresar`, `a_compensar` y `cero` (`a_cero` y `sin_actividad` son `cero`); `orientativo: true` y `aviso` con los textos fijos de `tax/limits.py`; `plazo_presentacion` es el plazo del modelo; `as_of` es el instante UTC del reloj inyectado; `moneda` siempre `EUR`; `contraparte` es el nombre del cliente o del proveedor y nunca su NIF, domicilio ni IBAN | Cambiar el contrato para que coincida con el backend: lo leen modelos y otro repositorio; adaptar es más barato |
| D-09 | **Vacío y error** *(decidida)*: `no_data` solo cuando el periodo pedido no tiene **ningún** documento (resumen del mes, del año y gastos por categoría); un trimestre sin actividad es un borrador con resultado `cero`; una búsqueda sin coincidencias devuelve la lista vacía sin error; un periodo futuro, fuera de 2000 a 2100, un `mes` con `trimestre` o parámetros incoherentes (`desde` posterior a `hasta`, `ambito` o `estado_cobro` con `tipo=gasto`) son `invalid_params` (P-02) | `no_data` también en la búsqueda vacía: obliga al modelo a tratar «cero resultados» como un fallo |
| D-10 | **Auditoría que falla cerrado** *(decidida)*: función nueva `app.log_agent_read(p_tool, p_params, p_conversation, p_duration_ms, p_ok)` (`SECURITY DEFINER`, `search_path = ''`, exige el rol `usuario` activo) que escribe en `activity_log` la acción `agent.tool_called` con categoría `data`, actor y dueño la misma persona; la herramienta, de la lista de las cinco; parámetros solo de una lista cerrada de claves con su tipo, y **del texto de `cliente` solo si lo había (`tiene_cliente`), nunca el texto**; duración y resultado; **nunca lo devuelto**. Va en una transacción corta aparte, **después de leer y antes de responder: si falla, la herramienta responde `internal` y no entrega datos**. La categoría es `data` y no `access` para que no aparezca en «Qué ha consultado tu gestor» (`gestor/reads.py` lista las del dueño con categoría `access`) | Falla abierto: más disponible, pero lecturas del agente sin rastro; auditar dentro de la transacción de lectura: no puede, es de solo lectura |
| D-11 | **`/mcp` fuera de OpenAPI** *(decidida)* (`include_in_schema=False`): su esquema es el contrato C3 y OpenAPI no lo describe bien (ADR-0011). Una guarda propia (`test_mcp_boundary.py`) sustituye a `test_operation_ids` y `test_openapi_drift` para esta ruta. Estados HTTP: `401` con `WWW-Authenticate: Bearer` si falta, está mal formado o no pasa la verificación del token; `403` si la cuenta no es `usuario` activo o si la petición lleva cabecera `Origin` (el agente llama de servidor a servidor, y un navegador nunca debe llegar aquí); `405`, `413`, `415` como en D-01. `Cache-Control: private, no-store` | Meterla en OpenAPI: ensucia el cliente generado del frontend con una ruta que no usa y un cuerpo que no es REST |
| D-12 | **Cableado del chat** *(decidida)*: `build_request` recibe el `mcp_url` configurado y `ChatService` emite el token por turno **después de leer el contexto y antes de `stream_chat`**, y lo pasa como `user_token`. El token no se guarda en la base de datos, no se registra y no sale en ningún evento SSE ni en el historial. Solo el rol `usuario` chatea (W-004 D-01), así que ningún otro rol recibe token | Emitir al abrir la conversación: un token de 5 minutos no cubre una conversación |
| D-13 | **El agente de E2E llama de verdad a `/mcp`** *(decidida)*: acepta `mcp_url` y `X-User-Token` en pareja (como dice C2 1.1.0) y, con un marcador `[tool:<nombre>;clave=valor;...]` en el último mensaje, hace `initialize`, `tools/list` y `tools/call` con el token como `Authorization: Bearer`, emite los eventos `tool_call` y una respuesta con el resultado del servidor, y falla con un error del agente si `/mcp` responde 401, 403 o un error de herramienta. Misma disciplina que `[fixture:...]`: sintético, con tope y sin escribir el mensaje. Para provocar el 401 y el 403 reales, `fallo=token` (token alterado) y `fallo=origen` (cabecera `Origin`) (Anexo B.6) | Un agente de E2E que no llama: la cadena completa quedaría sin probar hasta que cuadre-agents la ejerza |
| D-14 | **Ejemplos del contrato** *(decidida)*: los cinco ejemplos de `contracts/examples/mcp/` (uno por herramienta) ya existen y se validan con `validate_examples.py`; no se añade ninguno y una prueba comprueba que la salida real de cada herramienta tiene las claves de su ejemplo. **Sin subir la versión del contrato**: ningún esquema cambia. Se anota en `CHANGELOG.md` | Subir a 1.3.0: obligaría a cuadre-agents a una versión nueva sin que cambie nada de lo que lee |
| D-15 | **Respuesta de una herramienta** *(decidida)*: un resultado MCP con `content` (un bloque de texto con el JSON de la salida) y `structuredContent` (el mismo objeto), `isError: false`; un error de herramienta es `isError: true` con un `ToolError` del contrato en ambos sitios. Una herramienta desconocida, o `arguments` que no es un objeto, es un error JSON-RPC (`-32602`); los parámetros fuera de rango o de tipo equivocado son `invalid_params` **dentro del resultado**, para que el modelo pueda corregirlos | Todos los errores como JSON-RPC: el modelo no ve el motivo y no se corrige |

**Preguntas abiertas** (se resuelven con el visto bueno de las decisiones):

| ID | Pregunta | Estado |
|---|---|---|
| P-01 | ¿Basta un token de 300 s o conviene uno más corto (120 s)? Un turno de chat tiene el techo de la función (hasta 300 s, ADR-0016) y el agente reutiliza el token en todas las llamadas del turno | Decidido: 300 s |
| P-02 | ¿`no_data` o ceros cuando el mes o el año no tienen ningún documento? | Decidido: `no_data` solo con periodo vacío (D-09) |
| P-03 | La versión del protocolo MCP que acepta `initialize` y cómo la negocia el cliente de cuadre-agents | Decidido: `2025-06-18` y `2025-03-26`; se confirma con un cliente real en el hito 4 |

## 2. Objetivo

Que el chatbot pueda **responder con los datos de la persona sin poder cambiarlos ni ver los de nadie más**: que la web emita un token de 5 minutos por turno, que un servidor MCP de solo lectura lo acepte y compruebe en cada llamada que la persona sigue siendo un `usuario` activo, que las cinco herramientas devuelvan **las mismas cifras que las pantallas** ya calculadas (el modelo no suma ni calcula impuestos) y sin IBAN, domicilios ni NIF de terceros, y que cada lectura del agente quede registrada sin guardar lo leído.

## 3. Alcance explícito

### 3.1 Base de datos
- Una migración con `app.log_agent_read(p_tool text, p_params jsonb, p_conversation uuid, p_duration_ms integer, p_ok boolean) returns void` (D-10) y su `grant execute` a `authenticated`; pruebas de SQL propias en `backend/tests/rls/`. No hay tablas nuevas, así que `rls_matrix.yaml` solo gana la expectativa de la lectura de `activity_log` por categoría `data`.

### 3.2 Contrato
- Los ejemplos que faltan en `contracts/examples/mcp/` (D-14) y una nota en `contracts/CHANGELOG.md`. `tools.json` no se toca (se genera y no cambia).

### 3.3 Backend (FastAPI)
- `Settings`: `mcp_public_url`, `mcp_token_secret`, `mcp_token_secret_previous`; `.env.example`.
- `db/session.py`: `user_transaction(..., read_only=False)` (D-05).
- Paquete `cuadre/mcp/`: `token.py` (emisor y verificador, puros, con reloj inyectado), `protocol.py` (análisis y construcción de JSON-RPC, puro), `adapters.py` (del backend al contrato, puro), `errors.py`, `repository.py` (lecturas nuevas, SQL explícito), `service.py` (orquesta: verifica, relee rol, abre la transacción, ejecuta, audita, responde) y la ruta `api/routes_mcp.py` (D-11).
- Variantes `*_on(conn, ...)` de los servicios de trimestres, cierre mensual y reporte (D-06).
- `chat/rules.py` y `chat/service.py` (D-12); ajustes de las pruebas de W-004 que fijan `mcp_url is None`.

### 3.4 Frontend
- Ninguno: «Consultando tus datos…» y el evento `tool_call` ya existen (W-004).

### 3.5 Pruebas
- `backend/tests/mcp/` (token, protocolo, adaptadores, autenticación, las cinco herramientas, RLS a través del MCP, auditoría), `backend/tests/rls/test_agent_audit.py`, `backend/tests/rules/test_mcp_boundary.py`, ajustes en `backend/tests/chat/` y `backend/tests/agents/test_e2e_server.py` (el agente de E2E, D-13) y `frontend/e2e/chat.spec.ts` (la cadena completa).

## 4. Alcance excluido

- **Límite de frecuencia** de las llamadas y el despliegue real de `/mcp` en Vercel (ADR-0016: una spec de despliegue).
- **Herramientas de escritura** de cualquier tipo, y herramientas para el gestor o el administrador (D3, CONF-001 a): ningún otro rol recibe `mcp_url`.
- **El agente real**, el corpus (DEP-03) y el contenido legal del aviso (CONF-003): son de `cuadre-agents`.
- Un cliente MCP en la web, notificaciones de cambios de herramientas (`listChanged` es falso) y recursos o prompts MCP (solo herramientas).
- Cambiar el contrato C3, C1, C2 o C4.

## 5. Contrato de interfaces

### 5.1 Reglas

**Token** (D-02, D-03). Claims: `iss` = `cuadre-web`; `aud` = `cuadre-mcp`; `scope` = `mcp:read`; `sub` = id de la persona (UUID); `conv` = id de la conversación; `iat`; `exp` = `iat` + 300 s. Se rechaza todo lo demás: otro algoritmo (incluido `none`), el JWT de Supabase, otro `iss`, `aud` o `scope`, un `sub` que no sea UUID, un token caducado hace más de 5 s o emitido en el futuro. Con `MCP_TOKEN_SECRET_PREVIOUS` definido se acepta también lo firmado con él. El token nunca se escribe en un registro, un error, una traza ni la base de datos (NFR-11).

**Protocolo** (D-01, D-15). `initialize` devuelve la versión negociada, `capabilities: {tools: {listChanged: false}}` y `serverInfo` (`cuadre-web` y la versión del contrato); `tools/list` devuelve las cinco herramientas con `name`, `title`, `description`, `inputSchema`, `outputSchema` y `annotations` tal como las genera `export_schemas.py` (idénticas a las de `tools.json`); `tools/call` valida los argumentos con el modelo de entrada del contrato, ejecuta y valida la salida con el de salida antes de responder.

**Autorización por llamada** (D-03). Cada `tools/call` abre la transacción de solo lectura con el `sub` del token, comprueba `private.app_role()` igual a `usuario` y solo entonces ejecuta. Rol distinto, cuenta suspendida o sin perfil: `403` y no se ejecuta nada. La RLS hace el resto: una persona nunca lee filas de otra aunque el código se equivoque.

**Reglas de cada herramienta** (D-06 a D-09). Importes en céntimos enteros; fechas como `AAAA-MM-DD` en `Europe/Madrid`; `as_of` en UTC; nunca IBAN, domicilios ni NIF.
- `buscar_facturas`. `emitida` incluye las ordinarias y las rectificativas (estas, con importes negativos y `cobrada` nulo); `gasto` son los gastos registrados y no anulados (`ambito` nulo, `cobrada` nulo, `retencion_cents` la retención que lleve guardada, `contraparte` es el proveedor). `desde` y `hasta` son inclusivos y comparan la fecha de expedición o la del gasto. `cliente` busca el texto **literal** (`%`, `_`, comillas y barras no ensanchan la búsqueda) dentro del nombre. `ambito` y `estado_cobro` solo pueden coincidir con facturas emitidas ordinarias: con `tipo=todas` dejan fuera los gastos y las rectificativas, y con `tipo=gasto` son `invalid_params`. Orden: fecha descendente y luego id. `totales_emitidas` y `totales_gastos` son sobre todas las coincidencias; son nulos si el `tipo` o un filtro que solo vale para facturas excluyen esa clase, y ceros si la clase entra y no hay coincidencias. El texto de `cliente` no distingue mayúsculas.
- `resumen_mes` y `resumen_anio`. Las cifras son las de la pantalla Contabilidad mensual y el reporte (W-012, W-013): ingresos por ámbito (base sin IVA), gastos deducibles, rendimiento, `por_cliente`, `acumulado_anio_cents` y `n_facturas`. `estado` es `cerrado` o `en_curso` en el mes y nulo en el año, igual que `mes`. El resumen anual suma los meses y agrega `por_cliente` por cliente y ámbito.
- `borrador_trimestre`. Las cifras son las de la pantalla Trimestres (W-008, W-009): cada casilla con sus documentos (`id`, `tipo`, `numero`, `contraparte`; los totales no llevan documentos). `modelo` elige el 303, el 130 o ambos. `orientativo` es siempre verdadero.
- `gastos_por_categoria`. Gastos registrados y no anulados por categoría, con su nombre en español; `base_cents`, `iva_cents` (la cuota de IVA soportado), `total_cents` y `n`; sin `mes` ni `trimestre`, el año completo.

### 5.2 Base de datos

```sql
-- Anota que el agente leyó datos de la persona. Nunca lleva lo leído (D-10).
create function app.log_agent_read(p_tool text, p_params jsonb, p_conversation uuid, p_duration_ms integer, p_ok boolean) returns void
language plpgsql security definer set search_path = '';
```

Reglas: exige `private.app_role() = 'usuario'` y cuenta activa (`42501` si no); `p_tool` solo una de las cinco herramientas; `p_params` es un objeto cuyas claves son solo `tipo`, `desde`, `hasta`, `tiene_cliente`, `ambito`, `estado_cobro`, `limite`, `anio`, `mes`, `trimestre` y `modelo`, con tipo cadena corta, número o booleano (`invalid_read` si no); `p_duration_ms` entre 0 y 600.000; escribe con `private.log_activity('data', uid, 'usuario', uid, 'agent.tool_called', 'mcp_tool', p_tool, metadata)`, donde `metadata` lleva `params`, `conv`, `duration_ms` y `ok`. Ejecutable por `authenticated`; nadie más.

### 5.3 API HTTP

`POST /mcp`, JSON-RPC 2.0 con `Authorization: Bearer <token MCP>`. No lleva `operation_id` ni entra en OpenAPI (D-11).

| Caso | Respuesta |
|---|---|
| Token ausente, mal formado o no válido | `401` con `WWW-Authenticate: Bearer`, `application/problem+json` con `code: unauthorized` |
| Cuenta que no es `usuario` activo, o petición con `Origin` | `403` con `code: forbidden` |
| `GET` o `DELETE` | `405` con `Allow: POST` |
| Cuerpo mayor de 64 KB o `Content-Type` que no es JSON | `413` o `415` |
| JSON mal formado, lote o petición no válida, método desconocido | JSON-RPC `-32700`, `-32600` o `-32601` |
| Notificación (`notifications/initialized`) | `202` sin cuerpo |
| Herramienta desconocida o `arguments` que no es un objeto | JSON-RPC `-32602` |
| Parámetros no válidos, `no_data`, fallo interno o de auditoría | Resultado con `isError: true` y un `ToolError` (`invalid_params`, `no_data`, `internal`) |
| Éxito | Resultado con `content`, `structuredContent` y `isError: false` |

Todas llevan `Cache-Control: private, no-store`. Los registros llevan `request_id`, `user_id`, herramienta, código y duración, nunca el token ni los parámetros.

### 5.4 Backend

Módulos puros (`token`, `protocol`, `adapters`, `errors`) declarados como tales en `test_mcp_boundary.py`; solo `service.py` y `repository.py` tocan la base de datos (siempre vía `cuadre.db`); ni `cuadre.agents` importa `jwt` ni `cuadre.mcp` (el emisor vive fuera de `agents/`); nada de `cuadre.mcp` usa la service key. El servicio ejecuta la herramienta con `run_in_threadpool` (ADR-0015), no mantiene la conexión abierta más de lo que dura la lectura y abre una transacción de escritura distinta y corta solo para la auditoría.

### 5.5 Chat

`ChatService` emite el token con el id de la persona y el de la conversación y lo pasa a `stream_chat(..., user_token=token)`; `build_request` pone `mcp_url` en el `ChatRequest`. Sin `MCP_PUBLIC_URL` y secreto, ambos siguen nulos (D-04). El agente real recibe la pareja `mcp_url` y `X-User-Token` tal como define C2 1.1.0.

## 6. Restricciones técnicas

- **T-01** Sin SDK de MCP ni de modelos en este repositorio (ADR-0012); el servidor es código propio.
- **T-02** Sin `float` en ninguna cifra (RES-02): enteros en céntimos y `Decimal` solo dentro de las reglas existentes.
- **T-03** El modelo nunca suma ni calcula impuestos (RES-01): todo viene calculado por las reglas puras ya existentes y verificadas, no duplicadas.
- **T-04** La service key no se usa en nada de `cuadre.mcp` ni en la emisión del token; las lecturas van con la identidad de la persona.
- **T-05** Ni el token, ni los parámetros con texto libre, ni lo devuelto por una herramienta se escriben en un registro, una traza o la auditoría (NFR-11).
- **T-06** Sin trabajo tras la respuesta ni procesos persistentes (ADR-0016): cada llamada es independiente y no hay sesión MCP.
- **T-07** No se editan a mano `contracts/**/schemas/*.json`, `contracts/mcp/v1/tools.json`, `backend/openapi.json` ni `frontend/src/api/schema.d.ts`.
- **T-08** Todo el trabajo de una herramienta se hace en una sola transacción de solo lectura; ninguna herramienta escribe, ni siquiera la auditoría, que va en otra.
- **T-09** Datos solo sintéticos en pruebas y ejemplos; ningún secreto real en el repositorio (`MCP_TOKEN_SECRET` en `.env.example` es un marcador).
- **T-10** Toda tabla nueva del esquema `public` activa y fuerza RLS y se registra en `rls_matrix.yaml`; esta spec no crea tablas.

## 7. Criterios de aceptación (Given-When-Then)

**AC-01 · Descubrimiento.** *Given* un token válido de una persona `usuario` activa; *When* llama a `initialize` y a `tools/list`; *Then* recibe la versión negociada, `listChanged: false`, ningún `Mcp-Session-Id` y las cinco herramientas, idénticas (nombre, título, descripción, esquemas de entrada y de salida y anotaciones) a las de `contracts/mcp/v1/tools.json`.

**AC-02 · Token no válido.** *Given* un token caducado hace más de 5 s, con otra audiencia (incluido el JWT de Supabase), otro `scope`, otro `iss`, sin `sub` o con un `sub` que no es UUID, firmado con otro secreto, con algoritmo `none` o ES256, o sin cabecera `Authorization` o sin `Bearer`; *When* llama a cualquier método; *Then* `401` con `WWW-Authenticate` y sin ejecutar nada; y un token caducado hace 3 s todavía vale.

**AC-03 · Rotación del secreto.** *Given* un token firmado con el secreto anterior; *When* `MCP_TOKEN_SECRET_PREVIOUS` está definido; *Then* se acepta; *When* no lo está, o el token lleva un secreto desconocido; *Then* `401`.

**AC-04 · Rol y estado en cada llamada.** *Given* un token válido; *When* la cuenta es de un gestor o un administrador, está suspendida, o fue degradada o suspendida después de emitir el token; *Then* `403` y ninguna herramienta se ejecuta ni se audita.

**AC-05 · Protocolo estricto.** *Given* un token válido; *When* la petición lleva `Origin`, es `GET` o `DELETE`, pesa más de 64 KB, no es `application/json`, es un lote, es JSON mal formado, un método desconocido o una herramienta desconocida; *Then* respectivamente `403`, `405`, `413`, `415`, `-32600`, `-32700`, `-32601` y `-32602`; y `notifications/initialized` da `202` sin cuerpo.

**AC-06 · Solo lectura.** *Given* la transacción de una herramienta; *Then* es `READ ONLY` (un `INSERT` o un `UPDATE` dentro de ella falla), el rol es `authenticated` con la identidad del `sub`, y **no** lleva las claims del token MCP (`request.jwt.claims` no contiene `aud=cuadre-mcp`).

**AC-07 · Aislamiento (NFR-06).** *Given* dos personas con datos propios; *When* cada una usa su token con las cinco herramientas; *Then* solo ve lo suyo y ninguna cifra, id, nombre o número del otro aparece en una respuesta; y un token de una persona sin datos recibe listas vacías o `no_data`, nunca los de otra.

**AC-08 · `buscar_facturas`.** *Given* emitidas (ordinarias y rectificativas, de los tres ámbitos, cobradas y pendientes) y gastos; *When* se filtra por `tipo`, `desde` y `hasta` (inclusivos), `cliente` (texto literal, también con `%`, `_` y comillas), `ambito` y `estado_cobro`; *Then* salen las filas correctas ordenadas por fecha descendente, las rectificativas en negativo y con `cobrada` nulo, los gastos con `ambito` nulo, `limite` y `truncado` se respetan y `totales_emitidas` y `totales_gastos` suman **todas** las coincidencias.

**AC-09 · `buscar_facturas`, casos límite.** *Given* parámetros incoherentes (`desde` posterior a `hasta`, `ambito` o `estado_cobro` con `tipo=gasto`, `limite` 51 o 0, fechas mal formadas); *Then* `invalid_params` con un texto en español; *Given* una búsqueda sin coincidencias; *Then* lista vacía, totales a cero y sin error.

**AC-10 · `resumen_mes`.** *Given* un mes cerrado, uno en curso y uno terminado sin cerrar; *When* se pide; *Then* las cifras son idénticas a las de `GET /api/monthly-closings/{año}/{mes}` (`estado` `cerrado`, `en_curso` y `en_curso`), con `por_cliente`, `acumulado_anio_cents` y `n_facturas`; un mes futuro es `invalid_params` y un mes sin ningún documento es `no_data`.

**AC-11 · `resumen_anio`.** *Given* un año con actividad en varios meses; *Then* los totales son los de `GET /api/monthly-closings` del año, `por_cliente` suma los meses por cliente y ámbito, y `mes` y `estado` son nulos.

**AC-12 · `borrador_trimestre`.** *Given* los cinco trimestres simulados de W-008 B.1 y los cinco ejercicios de W-009 B.1; *When* se piden el 303, el 130 y ambos; *Then* cada casilla coincide al céntimo con `GET /api/tax/303` y `/api/tax/130`, con sus documentos (`id`, `tipo`, `numero`, `contraparte`), `resultado_cents` en valor absoluto con `resultado_tipo` correcto (`a_cero` y `sin_actividad` son `cero`), `plazo_presentacion`, `orientativo: true` y el aviso fijo.

**AC-13 · `borrador_trimestre`, casos límite.** *Given* un trimestre futuro, un trimestre fuera de 1 a 4 o un trimestre por encima de `QUARTER_MAX_DOCUMENTS`; *Then* `invalid_params`; *Given* un trimestre sin actividad; *Then* un borrador con resultado `cero`, no un error.

**AC-14 · `gastos_por_categoria`.** *Given* gastos de varias categorías, uno anulado y gastos sin factura; *When* se pide por mes, por trimestre y para el año completo; *Then* cada categoría lleva `base_cents`, `iva_cents`, `total_cents` y `n` correctos, con su nombre en español, `total` los suma, los anulados no cuentan, `mes` con `trimestre` es `invalid_params` y un periodo sin ningún gasto es `no_data`.

**AC-15 · Salidas válidas y sin `float`.** *Given* cualquier respuesta correcta de las cinco herramientas; *Then* valida contra su modelo de salida del contrato, todos los importes son enteros (un test recorre la respuesta serializada), `moneda` es `EUR`, `as_of` es un instante UTC del reloj inyectado y las fechas son las de `Europe/Madrid` (un documento emitido a las 23:30 del 31 de diciembre cuenta en ese día).

**AC-16 · Privacidad.** *Given* una persona con clientes con NIF y domicilio y un IBAN en su perfil; *Then* ninguna respuesta de ninguna herramienta contiene el IBAN, un domicilio ni un NIF de un tercero (se siembran con marcas únicas y se buscan en la respuesta serializada).

**AC-17 · Errores de herramienta.** *Given* argumentos fuera de rango o de tipo equivocado; *Then* el resultado lleva `isError: true` con `invalid_params` y un texto en español que no repite el valor recibido; *Given* un fallo inesperado; *Then* `internal` sin traza ni ruta; en ningún caso hay un error HTTP 500 con cuerpo.

**AC-18 · Auditoría sin contenido.** *Given* una llamada correcta a cualquiera de las cinco herramientas; *Then* `activity_log` recibe `agent.tool_called` (categoría `data`, actor y dueño la persona) con la herramienta, los parámetros de la lista cerrada, `conv`, `duration_ms` y `ok`; **no** contiene lo devuelto, ningún importe ni el texto de `cliente` (una búsqueda con una marca única no la deja en ninguna fila; solo `tiene_cliente`).

**AC-19 · La auditoría falla cerrado.** *Given* una lectura correcta; *When* `app.log_agent_read` falla; *Then* la herramienta responde `internal`, el cuerpo no contiene datos y no queda ninguna fila de auditoría a medias.

**AC-20 · La auditoría no se ve donde no debe.** *Given* lecturas del agente; *Then* no aparecen en «Qué ha consultado tu gestor» ni en la actividad del gestor o del administrador; y `app.log_agent_read` rechaza a un gestor, a un administrador y a una cuenta suspendida (`42501`) y rechaza una herramienta, una clave de `p_params` o un tipo fuera de la lista (`invalid_read`).

**AC-21 · El chat emite el token (D-12).** *Given* `MCP_PUBLIC_URL` y secreto configurados; *When* una persona `usuario` envía un mensaje; *Then* el agente recibe `mcp_url` y `X-User-Token` en pareja, el token es válido para esa persona y esa conversación con `exp` a no más de 300 s, y no se guarda en la base de datos, ni en el historial, ni en un registro, ni en un evento SSE; sin la configuración, el turno es idéntico al de hoy (sin `mcp_url` ni token).

**AC-22 · Otros roles.** *Given* un gestor o un administrador; *When* abren el chat; *Then* siguen recibiendo `403 forbidden` y no se emite ningún token para ellos.

**AC-23 · Contrato.** *Given* los ejemplos nuevos de `contracts/examples/mcp/`; *Then* validan contra el esquema JSON y el modelo Pydantic, `export_schemas.py --check` y `validate_examples.py` terminan con código 0 y el `CHANGELOG.md` los anota sin cambiar la versión del contrato.

**AC-24 · Cadena completa (D-13).** *Given* una cuenta con una factura emitida; *When* chatea con `[tool:resumen_mes;anio=...;mes=...]`; *Then* el servidor de agentes de E2E llama a `/mcp` con el token recibido, la pantalla enseña «Consultando tus datos…» y una respuesta que contiene la cifra del mes, y un `/mcp` que responde 401 o 403 al agente de E2E acaba en el error del chat que ya existe.

**AC-25 · Guardas.** *Given* el código nuevo; *Then* `test_mcp_boundary.py` pasa (módulos puros declarados, solo `service` y `repository` tocan la base de datos, `cuadre.agents` no importa `jwt` ni `cuadre.mcp`), `test_service_key_scope`, `test_no_llm_sdk`, `test_vercel_compat`, `test_operation_ids` y `test_openapi_drift` siguen en verde y `backend/openapi.json` y `frontend/src/api/schema.d.ts` no cambian.

## 8. Criterios de verificación ejecutables

### 8.1 Requisitos previos
Los de SPEC-W-015 §8.1: pila de Supabase en marcha, puertos 3100 (`E2E_WEB_PORT`), 8000 y 8765 libres, sin red y con datos sintéticos; memoria libre suficiente para los E2E (1 worker) y ninguna tarea mía anterior viva. `MCP_TOKEN_SECRET` y `MCP_PUBLIC_URL` definidos para las pruebas del chat y los E2E (valores sintéticos).

### 8.2 Secuencia (desde la raíz; todos terminan con código 0)

```powershell
pip install -r contracts/requirements.txt ; pip install -e contracts/python ; pip install -e "backend[dev]"
python contracts/tools/export_schemas.py --check ; python contracts/tools/validate_examples.py   # AC-23
npx supabase db reset                                              # aplica la migración nueva
pytest backend/tests/rls -m rls -q                                 # AC-18 a AC-20 y el resto de RLS
pytest backend/tests/mcp backend/tests/chat backend/tests/agents -q
pytest backend/tests -m "not rls" -q
ruff check backend ; ruff format --check backend
python backend/scripts/export_openapi.py --check
npm --prefix frontend run gen:api -- --check
npm --prefix frontend run lint ; npm --prefix frontend run typecheck ; npm --prefix frontend run test:unit
npm --prefix frontend run build ; npm --prefix frontend run check:bundle
E2E_WEB_PORT=3100 npm --prefix frontend exec -- playwright test e2e/chat.spec.ts --workers=1   # AC-24
```

**Comando único de la spec** (el de `tasks.json`): `pytest backend/tests/mcp`, además de los RLS, los del chat y de los agentes, la comprobación de contratos y el E2E del chat.

### 8.3 Correspondencia criterio → prueba (comprobada en el hito 8)

Rutas desde `backend/tests/` salvo que se diga otra cosa; todas existen.

| Criterio | Prueba |
|---|---|
| AC-01, AC-05 | `mcp/test_protocol.py` (puro) y `mcp/test_mcp_http.py` |
| AC-02, AC-03 | `mcp/test_token.py` (puro), `mcp/test_mcp_auth.py` y `mcp/test_mcp_config.py` (secretos, rotación y URL, D-04) |
| AC-04 | `mcp/test_mcp_auth.py` y `mcp/test_mcp_rls.py` |
| AC-06 | `mcp/test_mcp_rls.py` y `rls/test_read_only_transaction.py` |
| AC-07 | `mcp/test_mcp_rls.py` y la prueba de aislamiento de cada `mcp/test_tool_*.py` |
| AC-08, AC-09 | `mcp/test_tool_buscar_facturas.py` |
| AC-10, AC-11 | `mcp/test_tool_resumenes.py` |
| AC-12, AC-13 | `mcp/test_tool_borrador_trimestre.py` (los trimestres de B.1 de W-008 y W-009) |
| AC-14 | `mcp/test_tool_gastos_por_categoria.py` |
| AC-15 | `mcp/test_mcp_privacy.py` (enteros, `EUR`, `as_of` y validez de las cinco), `mcp/test_adapters.py` (puro) y las pruebas de `Europe/Madrid` de cada herramienta |
| AC-16 | `mcp/test_mcp_privacy.py` |
| AC-17 | Los casos de error de cada `mcp/test_tool_*.py`, `mcp/test_adapters.py` y `mcp/test_mcp_http.py` (`internal` sin traza) |
| AC-18, AC-19, AC-20 | `mcp/test_mcp_audit.py` y `rls/test_agent_audit.py` |
| AC-21, AC-22 | `chat/test_chat_mcp.py`, `chat/test_chat_rules.py` y `chat/test_chat_request.py` (sin configuración, como antes) |
| AC-23 | `contracts/tools/export_schemas.py --check`, `validate_examples.py`, `agents/test_contract_examples.py` y la prueba de la forma de los ejemplos de `mcp/test_mcp_privacy.py` |
| AC-24 | `frontend/e2e/chat.spec.ts`, `mcp/test_e2e_agent_mcp.py` y `agents/test_e2e_server.py` |
| AC-25 | `rules/test_mcp_boundary.py` y las guardas existentes |

### 8.4 Definición de hecho
La secuencia termina con código 0 en local y en CI; `pytest backend/tests/rls -m rls` pasa; `tasks.json` actualizado; ADR-0005, ADR-0012 y ADR-0013 enlazados; `CHANGELOG.md` anota los ejemplos del contrato; sin secretos ni datos reales.

## Anexo A · Orden de implementación (un commit por hito)

1. Spec y `tasks.json`. **Hecho** (2026-12-09).
2. Migración de la auditoría (`app.log_agent_read`) y pruebas de SQL. **Hecho** (2026-12-09, B.1).
3. Configuración, token (emisor y verificador puros) y `read_only` en `db/session.py`; guarda de frontera. **Hecho** (2026-12-09, B.2).
4. Servidor `/mcp`: JSON-RPC, autenticación, relectura del rol, errores y auditoría, con una herramienta mínima que valida el circuito; P-03 con un cliente MCP real. **Hecho** (2026-12-09, B.3).
5. `resumen_mes`, `resumen_anio` y `borrador_trimestre` con sus adaptadores y las variantes `*_on(conn)`. **Hecho** (2026-12-09, B.4).
6. `buscar_facturas` y `gastos_por_categoria` con sus lecturas nuevas; ejemplos del contrato. **Hecho** (2026-12-09, B.5).
7. Cableado del chat (`mcp_url` y token) y servidor de agentes de E2E con `[tool:...]`; `chat.spec.ts`. **Hecho** (2026-12-10, B.6).
8. Mutaciones, matriz criterio→prueba y cierre. **Hecho** (2026-12-10, B.7). CI de GitHub en verde (run 48523538823 sobre 0ec09d7, cinco trabajos, PR #4): la spec queda `hecha`.

## Anexo B · Decisiones que esta spec deja a la implementación

- Nombre de la migración y de los módulos de pruebas; el texto exacto en español de los errores `invalid_params` y de `no_data`.
- Cómo se obtienen `numero` y `contraparte` de los documentos de cada casilla sin tocar los modelos de `tax/` (propuesta: una lectura por lote de los ids dentro de la misma transacción).
- La definición exacta de `acumulado_anio_cents` (la misma que la pantalla Contabilidad mensual) y de `n_facturas` (emitidas del periodo), que se fija con la prueba contra esa pantalla.
- Dependencia externa abierta: `cuadre-agents` debe llamar a `/mcp` con `Authorization: Bearer <X-User-Token>`, usar la versión de protocolo negociada (P-03) y aceptar el 401 y el 403 como errores de herramienta; hasta entonces solo funcionan el servidor de agentes de E2E y las pruebas de la web.
- La verificación en un despliegue real de Vercel (ADR-0016) no entra aquí.

### B.1 Hito 2 · Auditoría de las lecturas del agente · 2026-12-09

- **Migración** `supabase/migrations/20261209100000_agent_audit.sql`: `app.log_agent_read(p_tool, p_params, p_conversation, p_duration_ms, p_ok)` como en §5.2. El rol `usuario` activo lo exige `private.app_role()`, que ya pide `status = 'active'`, así que un gestor, un administrador y una cuenta suspendida reciben `42501`. Los errores de contenido son `P0001 invalid_read` con `detail` `tool`, `params`, `duration` u `ok`. Los valores de `p_params` son cadena de hasta 32 caracteres, número o booleano (un `null` no vale). `p_params` nulo se guarda como `{}` y `p_conversation` puede ser nulo. Solo `authenticated` puede ejecutarla.
- **Pruebas** `backend/tests/rls/test_agent_audit.py` (30 casos): la fila completa (categoría `data`, actor y dueño la persona, `mcp_tool`, metadata exacta), las cinco herramientas, todas las claves de la lista, el texto de `cliente` que nunca llega al registro, el rechazo del gestor (con vínculo activo), del administrador y de la cuenta suspendida, trece casos de `invalid_read` sin fila a medias, los límites inclusivos, que la lectura solo la ve la persona (ni su gestor ni otro autónomo ni el administrador), que no hay filas `access` y los privilegios de `anon` y `authenticated`. `rls_matrix.yaml` no cambia: no hay tablas nuevas.
- **Mutaciones** sobre la función, aplicadas a la base local y restauradas después: **13 de 13 detectadas** (sin comprobar el rol, rol de administrador admitido, sin lista de herramientas, falta una herramienta, clave extra permitida, sin comprobar el tipo del valor, cadena sin tope, duración sin tope superior o negativa, `ok` nulo, categoría `access`, sin `conv` y actor nulo).
- **Resultados** (migración aplicada con `supabase migration up`, sin reiniciar la base): **RLS 2.029 correctas**, backend sin RLS 5.476, `ruff check` y `ruff format --check`, `export_schemas --check` y `validate_examples`, todos con código 0.
- **Pendiente de este hito para el hito 4**: la prueba de que una lectura del agente no sale en la pantalla «Qué ha consultado tu gestor» por la API (AC-20 completo) se hará con el servidor `/mcp`; aquí solo se prueba que la fila no tiene categoría `access`.

### B.2 Hito 3 · Configuración, token y transacción de solo lectura · 2026-12-09

- **Configuración** (`cuadre/config.py`, `cuadre/mcp/config.py`): `MCP_PUBLIC_URL`, `MCP_TOKEN_SECRET` y `MCP_TOKEN_SECRET_PREVIOUS` (vacío es ausente). `get_mcp_config` da `None` sin URL, sea cual sea el secreto, y con URL exige un secreto de al menos 32 **bytes** (también el anterior), `https` salvo con `APP_ENV=local`, sin usuario, contraseña, consulta ni fragmento, y una ruta que acabe en `/mcp`; la URL se normaliza sin barra final. `create_app` la valida al arrancar (`app.state.mcp_config`): una configuración mala impide arrancar y los mensajes nombran la variable, nunca el valor. `.env.example` ya no trae el marcador `<random-32-bytes>` (17 caracteres no valdrían) y recoge las tres variables con su regla. `write-env.mjs` no se toca: no escribe variables de agentes ni de MCP.
- **Token** (`cuadre/mcp/token.py`, puro): `issue_token` (HS256, `iss`, `aud`, `scope`, `sub`, `conv`, `iat` y `exp = iat + 300`, sin el rol ni nada más) y `verify_token` con reloj y secretos inyectados. Verifica la cabecera (solo HS256: rechaza `none`, HS384, HS512, ES256 y RS256 antes de tocar la firma), la firma con el secreto actual y el anterior, `iss`, `aud` y `scope` exactos, `sub` y `conv` como UUID en minúsculas, tiempos enteros, vida máxima de 300 s, caducidad y emisión futura con 5 s de holgura y un tope de 2.048 caracteres. Todo fallo es `InvalidMcpToken` con un código corto para el registro (nunca el token ni el secreto). Se calcula el instante sin `fromtimestamp` para que la guarda de reloj siga valiendo para el módulo.
- **`read_only`** (`db/session.py`): `user_transaction(..., *, read_only=False)` ejecuta `SET TRANSACTION READ ONLY` antes de cualquier otra sentencia. Con él, cualquier escritura (también `app.log_agent_read`) da `25006` y no deja nada, y la transacción no se puede reabrir (`25001`). Las claims siguen siendo `sub` y `role` con la `aud` de `authenticated`, no la del token MCP.
- **Guarda de frontera** `backend/tests/rules/test_mcp_boundary.py`: cada módulo de `cuadre.mcp` declarado puro o no; los puros sin base de datos, red, FastAPI, Pydantic, configuración ni agentes (con `jwt` permitido solo en `token.py`) y sin reloj; ningún SDK de MCP ni de modelos; la base de datos solo en `service.py` y `repository.py`; sin service key; y `cuadre.agents` ni emite ni importa el token.
- **Pruebas:** 76 en `backend/tests/mcp/` (`test_token.py`, `test_mcp_config.py` con el arranque de la app), 8 de la guarda y 9 en `backend/tests/rls/test_read_only_transaction.py`.
- **Mutaciones** sobre el token, la configuración y `user_transaction`: **26 de 26 detectadas**. Una sobrevivía (quitar el tope de longitud del token) y se añadió la prueba que falta.
- **Resultados** (con la migración del hito 2 ya aplicada, sin reiniciar la base): backend sin RLS **5.560**, RLS **2.038**, `ruff check` y `ruff format --check`, `export_schemas --check`, `validate_examples` y `export_openapi --check`, todos con código 0. El proyecto no usa mypy ni pyright en el CI.
- **Hallazgos:** `user_transaction` no puede reabrirse en escritura desde dentro; el `SET TRANSACTION READ ONLY` debe ir antes del `SET LOCAL ROLE` porque, tras cualquier consulta, PostgreSQL lo rechaza.

### B.3 Hito 4 · Servidor `/mcp` · 2026-12-09

- **Módulos** (`cuadre/mcp/`): `protocol.py` (puro: análisis de JSON-RPC, resultados de herramienta, negociación de versión, parámetros de la auditoría), `registry.py` (el catálogo, idéntico al de `tools.json`, y el registro de lecturas), `repository.py` (`private.app_role()` y `app.log_agent_read`), `service.py` (verifica, abre la transacción `READ ONLY`, relee el rol, despacha, valida la salida y audita en otra transacción) y `api/routes_mcp.py` (`POST /mcp` y los demás métodos, ambos con `include_in_schema=False`). `main.py` crea el servicio al abrir el pool si hay configuración.
- **Decisiones de implementación** (la spec lo dejaba abierto o lo daba por supuesto):
  - **El rol se relee en todo método autenticado**, no solo en `tools/call`: una cuenta de gestor, de administrador, suspendida, sin perfil o degradada después de emitir el token recibe `403` también en `initialize`, `ping` y `tools/list`, y al volver a ser `usuario` vuelve a pasar. `401` va antes que cualquier lectura del cuerpo.
  - **Los errores de protocolo (`-32700`, `-32600`, `-32601`, `-32602`) llevan HTTP `200`** con el error JSON-RPC en el cuerpo, para que un cliente MCP lea el mensaje en vez de un error HTTP.
  - **Sin configuración, `POST /mcp` da `404`**; `PUT`, `PATCH`, `GET` y `DELETE` dan `405` con `Allow: POST` y `Cache-Control: private, no-store`, igual que todas las respuestas, incluidos `401`, `403`, `413` y `415`.
  - **El contrato ignora los campos desconocidos** (`extra="ignore"`, C3): un argumento de más no es `invalid_params`. El texto de `invalid_params` nombra los campos que fallan y nunca los valores.
  - **Una herramienta sin lectura todavía** (hasta los hitos 5 y 6) responde `internal` «Esta herramienta no está disponible todavía.» y se audita con `ok=false`; `tools/list` sigue listando las cinco. Las pruebas del circuito inyectan handlers que devuelven los ejemplos del contrato.
  - **Se audita toda llamada a una herramienta conocida**, también la de argumentos no válidos (`ok=false`, con los parámetros simples que el cliente mandó). Una llamada a una herramienta desconocida o con `arguments` que no es un objeto es un error JSON-RPC y no se audita.
  - **`registry.py` importa `psycopg` solo para anotar tipos** (bajo `TYPE_CHECKING`): la guarda sigue exigiendo que la base de datos solo la toquen `service.py` y `repository.py`.
- **P-03 con un cliente MCP real:** el SDK oficial `mcp` 2.3.0, instalado en un entorno desechable **fuera del repositorio** (T-01: no entra en ninguna dependencia), con el transporte `streamable-http` contra `uvicorn` en local. Hizo `initialize` (versión negociada `2025-06-18`, `listChanged: false`, `serverInfo` `cuadre-web` 1.2.0), `tools/list` (las cinco herramientas con las cuatro anotaciones) y dos `tools/call` (los errores `internal` e `invalid_params` llegan como resultado, con `is_error` verdadero y `structured_content`). No necesitó sesión ni SSE. La versión `2025-03-26` solo se ha comprobado con las pruebas de negociación, no con un cliente real; ningún cliente de `cuadre-agents` se ha probado todavía.
- **Pruebas:** `backend/tests/mcp/` pasa de 76 a 192 (`test_protocol.py`, `test_mcp_http.py`, `test_mcp_auth.py`, `test_mcp_rls.py`, `test_mcp_audit.py` y un `conftest.py` con la aplicación real, la base de datos real y un cliente JSON-RPC) y la guarda `test_mcp_boundary.py` de 8 a 12 (la ruta fuera de OpenAPI y del cliente generado, `include_in_schema=False` y `operation_id` en cada decorador, sin `cuadre.agents` y nada que identifique un token o un texto de cliente en `extra=` de un registro). Cubren AC-01 a AC-06 y AC-18 a AC-20 con el circuito completo; AC-07, AC-08 a AC-16 y el resto de AC-17 esperan a las lecturas reales.
- **Mutaciones** del servidor, la ruta, el protocolo y el repositorio: **25, 24 detectadas y 1 equivalente** (quitar la comprobación por `Content-Length` no cambia el resultado: el límite en streaming responde igualmente `413`; solo evita leer el cuerpo). Una sobrevivía de verdad (volcar el token en un campo `extra` del registro, que `caplog.text` no muestra) y se reforzó la prueba para mirar todos los campos de cada registro y la guarda para mirar también los valores.
- **Resultados** (migración del hito 2 aplicada, sin reiniciar la base): backend sin RLS **5.680**, RLS **2.038**, `ruff check` y `ruff format --check`, `export_schemas --check`, `validate_examples`, `export_openapi --check` y `gen:api --check` (sin cambios: `/mcp` no entra en OpenAPI), todos con código 0.

### B.4 Hito 5 · `resumen_mes`, `resumen_anio` y `borrador_trimestre` · 2026-12-09

- **Variantes `*_on(conn, …)`** (D-06) sin cambiar comportamiento ni rutas: `MonthlyClosingService.month_on` y `months_on` (con `_year_on`, `_detailed_on` y la validación compartida), y `QuarterService.modelo_303_on` y `modelo_130_on`. Las suites de W-008, W-009, W-012 y W-013 siguen verdes sin tocarlas.
- **Módulos nuevos** (`cuadre/mcp/`): `adapters.py` (puro; lee los modelos del backend por atributos, sin importarlos), `tools.py` (`build_handlers(pool, clock)`: cada herramienta llama a la variante `*_on` con la conexión de la transacción `READ ONLY` y traduce los `ProblemError` de los servicios al contrato) y `document_refs` en `repository.py` (una consulta por tipo para el número y la contraparte de los documentos de las casillas). `main.py` registra los tres handlers al abrir el pool.
- **Decisiones de implementación:**
  - **Un mes tiene documentos** si tiene alguna factura, un gasto con importe, un importe distinto de cero o algún cliente: una **rectificativa** no cuenta en `n_facturas` pero mueve el mes. Sin ninguno, y también cuando el mes es anterior a la primera actividad (`closing_not_found`), es `no_data`; el año, si ninguno de sus meses los tiene. Este defecto lo encontró la prueba con datos reales (un mes con solo una rectificativa daba `no_data`) y está cubierto con prueba unitaria y de base de datos.
  - **`resultado_cents` es el absoluto con el tipo** (`a_ingresar` o `a_compensar`); `a_cero`, `sin_actividad` y el `nada_que_ingresar` del 130 son `cero` **con importe 0**, para no entregar un importe positivo con tipo «cero» (el 130 puede salir negativo y no se arrastra).
  - **Documentos:** cada casilla lista los de verdad (`emitida` con el número de la factura y el nombre del cliente, `gasto` con el número de la factura del proveedor, si lo hay, y el proveedor); el trimestre anterior de la casilla 05 del 130 no es un documento y no sale. Nunca NIF, domicilio ni IBAN.
  - **`plazo_presentacion` y `aviso`** son los del primer modelo del borrador (el 303 y el 130 vencen el mismo día y comparten el aviso de borrador orientativo). `modelo=ambos` devuelve el 303 y luego el 130, idénticos a pedir cada uno por separado.
  - **El año** suma los meses que enseña la pantalla (`acumulado_anio_cents` es el total del año; en un mes es el `ytd_cents` de la pantalla) y agrega `por_cliente` por cliente y ámbito, de mayor a menor importe y, a igualdad, por nombre. Un día se cuenta en `Europe/Madrid`: a las 23:30 UTC del 31 de diciembre ya es enero para el MCP.
- **Pruebas** (`backend/tests/mcp/`): `test_adapters.py` (35, puro), `test_tool_resumenes.py` (26: las cifras idénticas a `GET /api/monthly-closings`, los tres estados del mes, los errores, el mes con hueco, la rectificativa sola, Madrid, el aislamiento entre personas y la auditoría), `test_tool_borrador_trimestre.py` (26: los cinco trimestres de W-008 B.1 y los cinco ejercicios de W-009 B.1 al céntimo contra lo calculado a mano y contra `/api/tax/303` y `/api/tax/130`, los dos modelos, el trimestre vacío, futuro o fuera de rango, el tope de documentos y el IVA ilegible) y `test_mcp_privacy.py` (3: IBAN, domicilios y NIF de clientes y proveedores sembrados con marcas únicas, también en las copias de las facturas, que no aparecen en ninguna respuesta; enteros, `EUR`, `as_of` del reloj y salida válida contra su modelo). Se actualizó la prueba del hito 4 que usaba `resumen_mes` como herramienta sin lectura (ahora `gastos_por_categoria`).
- **Prueba con el cliente real** (el SDK `mcp` 2.3.0 desechable fuera del repositorio): las tres herramientas y un mes sin actividad contra los datos de la base local, sin errores de servidor.
- **Mutaciones:** **30 de 30 detectadas** sobre los adaptadores, `tools.py`, `document_refs` y las variantes de la contabilidad mensual (estados, ámbitos, rendimiento, acumulados, orden y suma por cliente, signo y tipo del resultado, el importe 0 del tipo «cero», el trimestre anterior, el aviso, la hora UTC, `no_data`, la selección de modelos, la traducción de errores, el NIF del cliente y la validación del periodo). Una no se aplicó a la primera por el formato del código y se repitió a mano: detectada.
- **Resultados** (migración del hito 2 aplicada, sin reiniciar la base): backend sin RLS **5.767**, RLS **2.038**, `ruff check` y `ruff format --check`, `export_schemas --check`, `validate_examples` y `export_openapi --check`, todos con código 0.

### B.5 Hito 6 · `buscar_facturas` y `gastos_por_categoria` · 2026-12-09

- **Lecturas nuevas** (`cuadre/mcp/repository.py`, SQL explícito, solo lectura): `search_documents` y `search_totals` comparten una CTE que une las facturas emitidas (también las rectificativas, con sus importes negativos) y los gastos no anulados con las mismas columnas; las filas salen por fecha descendente y luego por id, cortadas a `limite + 1` (la de más solo avisa de `truncado`) y los totales se suman en la base sobre **todas** las coincidencias. `expenses_by_category` agrupa en la base los gastos no anulados de `[inicio, fin)`, sin tope de filas que cortar.
- **Adaptadores y herramientas** (`adapters.py`, puro, y `tools.py`): `search_filters` valida la combinación (`desde` posterior a `hasta`, `ambito` o `estado_cobro` con `tipo=gasto`, `cliente` en blanco), `search_result`, `period_bounds` y `category_summary`. Con esto **las cinco herramientas tienen lectura real**; el registro vacío de `registry.py` queda solo para las pruebas.
- **Decisiones de implementación** (corrigen texto de §5.1 y D-14, ya actualizados):
  - **`retencion_cents` de un gasto es la retención que lleva guardada**, no cero: así `base + iva − retención = total` en las facturas y en los gastos y no se pierde un dato (§5.1 decía cero).
  - **Los totales son nulos si el `tipo` o un filtro que solo vale para facturas (`ambito`, `estado_cobro`) excluyen esa clase**, y ceros si la clase entra y no hay coincidencias. `n` cuenta los documentos, rectificativas incluidas.
  - **El texto de `cliente` es literal y no distingue mayúsculas** (`strpos(lower(…), lower(…))`, sin `LIKE`): `%`, `_`, comillas y barras valen lo que son. Se busca en el nombre del cliente de las facturas y en el del proveedor de los gastos; una rectificativa lleva el nombre del cliente de su factura y también sale.
  - **`ambito` y `estado_cobro`** solo coinciden con facturas ordinarias: con `tipo=todas` dejan fuera los gastos y las rectificativas (que no se cobran), y la rectificativa lleva `cobrada` nulo.
  - **`gastos_por_categoria`:** `iva_cents` es la cuota de IVA soportado de las categorías; `total_cents` es el total guardado de cada gasto (base + IVA − retención), y la retención solo va en el `total` del contrato; el `total` suma las categorías; el orden es de más a menos total y, a igualdad, por nombre; `no_data` solo si el periodo no tiene ningún gasto; un trimestre o un mes en curso son válidos y uno que no ha empezado es `invalid_params`; el día se cuenta en `Europe/Madrid`.
  - **D-14 (ejemplos del contrato):** los cinco ejemplos de `contracts/examples/mcp/` **ya existían**, así que no se añade ninguno; una prueba (`test_mcp_privacy.py`) comprueba que la salida real de cada herramienta tiene las claves de su ejemplo. Se anota en `contracts/CHANGELOG.md` sin cambio de versión: ningún esquema ni `tools.json` cambia.
- **Pruebas** (`backend/tests/mcp/`): `test_tool_buscar_facturas.py` (44: ordinarias, rectificativas y gastos, los tres ámbitos, cobradas y pendientes, los filtros y sus combinaciones, texto literal con `%`, `_`, comillas y barras, rango inclusivo, orden estable, corte a `limite` con 55 gastos y los totales de todos, argumentos incoherentes y mal formados, sin coincidencias, aislamiento, las mismas facturas que `GET /api/invoices` y la auditoría sin el texto de `cliente`), `test_tool_gastos_por_categoria.py` (20: año, mes y trimestre, anulados fuera, retención, nombres en español, `no_data`, futuro, Madrid y aislamiento), ampliación de `test_adapters.py` (65 en total) y de `test_mcp_privacy.py` (ahora con las cinco herramientas, incluida la forma de cada ejemplo). La prueba del hito 4 de «herramienta sin lectura» usa `mcp.serve({})`.
- **Mutaciones:** **35 de 35 detectadas** sobre el SQL (`LIKE` en vez de `strpos`, sin `lower`, los bordes del rango, el orden y el desempate, los anulados, el ámbito y el cobro en las rectificativas, los totales de solo las primeras filas y el total por categoría), los adaptadores y `tools.py`.
- **Resultados** (migración del hito 2 aplicada, sin reiniciar la base): backend sin RLS **5.864**, RLS **2.038**, `ruff check` y `ruff format --check`, `export_schemas --check`, `validate_examples` y `export_openapi --check`, todos con código 0.

### B.6 Hito 7 · Cableado del chat y agente de E2E que llama a `/mcp` · 2026-12-10

- **Chat (D-12):** `rules.build_request(..., mcp_url=None)` pone la URL configurada; `ChatService` recibe la `McpConfig` (`routes_chat.get_service` pasa `app.state.mcp_config`) y, con configuración, emite `issue_token(secreto, persona, conversación, reloj)` **después de `_begin`** (mensaje guardado y contexto leído) y justo antes de `stream_chat`, que lo recibe como `user_token`. El token es una variable local: no entra en `Prepared`, ni en la base, ni en un registro, ni en un evento SSE. Sin `MCP_PUBLIC_URL` el turno es el de siempre (`mcp_url` nulo y sin token). Solo `usuario` llega al servicio (`require_role_detached`): gestor y administrador siguen con 403 y sin token.
- **Agente de E2E (D-13)** (`backend/tests/agents/e2e_server.py`):
  - **Pareja:** acepta `mcp_url` y `X-User-Token` juntos (los `[fixture:…]` se sirven igual con ellos o sin ellos) y responde 400 a uno sin el otro.
  - **Llamada:** con `[tool:<nombre>;clave=valor;…]` (dígitos como enteros, el resto como texto) emite `tool_call started` y llama de verdad a `/mcp`: `initialize`, `notifications/initialized`, `tools/list` (la herramienta debe estar) y `tools/call`, con `Authorization: Bearer <X-User-Token>` y la versión negociada.
  - **Respuesta:** emite `tool_call finished` y una respuesta «Según tus datos (<herramienta>): <texto del resultado>» (hasta 2.000 caracteres, en trozos), `usage` y `done`.
  - **Fallo:** un estado distinto de 200, un error JSON-RPC, `isError`, una herramienta que no está o un `/mcp` que no responde acaban en `tool_call failed` y `error tool_error`, como `error_tool.sse`.
  - **Fallos provocados:** `fallo=token` manda el token con la firma cambiada (401 real) y `fallo=origen` manda una cabecera `Origin` (403 real).
  - **Disciplina:** solo llama a `http(s)://127.0.0.1` o `localhost`, espera 10 s como mucho, admite respuestas de hasta 256 KB y no escribe ni el mensaje ni el token.
- **E2E:** `playwright.config.ts` arranca la API con `MCP_PUBLIC_URL=<API>/mcp` y un `MCP_TOKEN_SECRET` sintético; `InvoicesApi.monthTotal` lee `total_cents` de `/api/monthly-closings/{año}/{mes}`.
- **Pruebas:**
  - `backend/tests/chat/test_chat_mcp.py` (7, AC-21 y AC-22): `mcp_url` y token en pareja; `verify_token` da la persona, la conversación y `exp − iat = 300`; un token nuevo en cada turno con la hora de ese turno; el token no está ni en `chat_messages`, `chat_conversations` o `activity_log`, ni en el SSE, ni en el detalle de la conversación, ni en los registros; gestor y administrador, 403 y sin token; sin configuración, como hoy; y el orden contexto → token → flujo.
  - `backend/tests/mcp/test_e2e_agent_mcp.py` (30): el agente de E2E contra el `/mcp` real servido con uvicorn y los datos de `story`. Cubre el marcador, la respuesta con los ingresos de septiembre y la fila de auditoría de esa persona, y que otra persona no ve esos datos. Cubre también 401, 403, `no_data`, `invalid_params`, herramienta desconocida, token caducado, URL no local y `/mcp` caído, cada uno con su motivo, y que no escribe ni el token ni el mensaje.
  - En `test_e2e_server.py`, la prueba de «sin herramientas todavía» pasa a ser la de la pareja.
  - En `frontend/e2e/chat.spec.ts` (AC-24), una factura emitida por la API y `[tool:resumen_mes;anio;mes][pace=800]`. Comprueba que se ve «Consultando tus datos…», que la respuesta lleva el `total_cents` del mes que da la contabilidad mensual y no lleva la nota de «sin fuente», y que `fallo=token` acaba en el texto de error de siempre. El presupuesto de envíos de la suite pasa de 17 a 19.
- **Decisiones de implementación:** el texto de la respuesta del agente de E2E es el JSON del resultado tal cual (no inventa ni redondea cifras); los marcadores `fallo=` provocan el 401 y el 403 con el servidor real en lugar de simularlos. Antes de un segundo envío la prueba espera a la dirección `?c=` (el campo se vuelve a montar y un `fill` anterior se perdía).
- **Mutaciones:** **15 de 15 detectadas** sobre el chat (sin token, `mcp_url` nulo en el servicio y en la regla, conversación equivocada en el token, reloj del sistema, token en un registro, ruta sin la configuración) y el agente de E2E (sin exigir la pareja, sin token alterado, sin `Origin`, `isError` ignorado, cualquier host, estado HTTP ignorado, sin `tools/list`, sin `finished`). Tres sobrevivieron a la primera, porque el fallo acababa en `tool_error` por otra vía, y se cubrieron con una prueba del motivo exacto de cada fallo.
- **Resultados:**
  - Backend sin RLS **5.901** y RLS **2.038**.
  - `ruff check`, `ruff format --check`, `export_schemas --check`, `validate_examples` y `export_openapi --check`, todos con código 0.
  - `npm run lint` y `typecheck` sin errores.
  - `chat.spec.ts` en los seis proyectos con un worker: **106 correctas** y 5 omitidas, que son la prueba que solo corre en `chromium-1440`.

### B.7 Hito 8 · Mutaciones finales, matriz y cierre · 2026-12-10

- **Mutaciones finales** sobre el código final:
  - Se repitieron los cuatro lotes de los hitos 4 a 7: servidor, autenticación, solo lectura y auditoría (25); resúmenes y borrador (30); búsqueda y categorías (35); chat y agente de E2E (15).
  - Se añadió un lote transversal de 5: token de una hora, `TOKEN_TTL_SECONDS` ampliado, margen de reloj de 10 minutos, auditoría dentro de una transacción de solo lectura y chat abierto a gestor y administrador.
  - **108 de 110 detectadas.** La de «error desconocido con su texto» se repitió a mano, porque el formato partía la línea; detectada.
  - **2 equivalentes:**
    - quitar el límite por `Content-Length`: el límite que corta el cuerpo a medida que llega sigue rechazando lo que pasa de 64 KB (ya visto en el hito 4);
    - abrir `POST /api/chat` a gestor y administrador: la función de la base que guarda el mensaje también los rechaza, con el mismo 403 y sin emitir token. Es una segunda barrera, no un hueco.
- **Matriz §8.3** comprobada contra las pruebas que existen:
  - Sale `test_mcp_output.py`, que no llegó a escribirse: lo que iba a probar, la validez y los enteros de las cinco salidas, está en `test_mcp_privacy.py`.
  - Entran `test_e2e_agent_mcp.py`, `test_mcp_config.py`, `rls/test_read_only_transaction.py` y la prueba de la forma de los ejemplos.
- **Secuencia de §8.2** completa en local, con `npx supabase db reset` (decisión de la persona; la base local se volvió a sembrar con `seed.sql`), todos los pasos con código 0:
  - Contratos: `export_schemas --check` (9 esquemas, contrato 1.2.0) y `validate_examples` (55 documentos).
  - RLS: **2.038**. La primera pasada tuvo un fallo de la prueba intermitente de W-007 (`test_the_rectifying_checks_by_name`, ajena a esta spec), que pasó 3 de 3 veces sola, y la suite entera pasó en la segunda.
  - Pruebas de MCP, chat y agentes: **1.264**. Backend sin RLS: **5.901**.
  - `ruff check`, `ruff format --check`, `export_openapi --check` y `gen:api --check` (`/mcp` sigue fuera de OpenAPI).
  - Frontend: `lint`, `typecheck` y `test:unit` (511), `build` y `check:bundle`.
  - `chat.spec.ts` en los seis proyectos con un worker: **106 correctas** y 5 omitidas (la prueba que solo corre en `chromium-1440`).
- **Lo que no se ha hecho:**
  - (Resuelto el 2026-12-10.) El CI de GitHub se ejecutó en el PR #4 (run 48523538823 sobre 0ec09d7) y salió en verde con los cinco trabajos, entre ellos RLS (NFR-06) y el E2E de Playwright: la spec pasa a `hecha`.
  - `cuadre-agents` sigue sin llamar a `/mcp`, una dependencia externa abierta (Anexo B): hasta entonces la cadena solo la ejerce el agente de E2E.
  - La prueba intermitente de W-007 no se corrige aquí, porque está fuera del alcance de esta spec.
