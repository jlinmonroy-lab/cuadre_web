---
tipo: spec
id: SPEC-W-015
titulo: Administración: cuentas, roles y base de conocimiento del chatbot
estado: en-progreso
prioridad: must
riesgo: bajo
historias: []
requisitos: [RF-019]
nfr: [NFR-06, NFR-07]
restricciones: [RES-05, RES-06, RES-07]
adr: [0003, 0005, 0006, 0012, 0015, 0016, 0017]
depende_de: [SPEC-W-001, SPEC-W-004]
bloquea: []
fecha: 2026-11-17
---

# SPEC-W-015 · Administración: cuentas, roles y base de conocimiento del chatbot

> El administrador **lista las cuentas, cambia roles y suspende o reactiva** (sobre las funciones `app.admin_set_*` de W-001, con una protección nueva contra quedarse sin administradores) y **mantiene la base de conocimiento (KB) del chatbot**: documentos de ayuda de la app y fuentes oficiales, versionados, que se publican y se envían al agente por un contrato nuevo (C4, versión 1.2). El administrador sigue sin ver ningún dato financiero (D3).

## 1. Contexto

**Situación de partida.**
- `app.admin_set_role(p_target, p_role)` y `app.admin_set_status(p_target, p_status)` existen (W-001): comprueban `private.is_admin()` (`42501`), rechazan modificarse a uno mismo (`cannot_modify_self`), bloquean la fila (`target_not_found`) y escriben `activity_log` con categoría `account` en la misma transacción.
- `profiles_select` deja al administrador leer todas las filas (id, correo, `display_name`, rol, estado, alta) y `activity_log_select_admin` le deja leer la categoría `account`. No hay política suya sobre ninguna tabla financiera ni sobre `chat_*`.
- `/admin` es una portada con «Cuentas» y «Base de conocimiento» en «Próximamente»; el menú del administrador tiene «Cuentas» desactivada.
- `cuadre.agents` tiene `AgentsClient` con `FakeAgentsClient` y `HttpAgentsClient` (C1, C2). El contrato está en 1.1.0 y `contracts/CHANGELOG.md` deja la KB «pendiente para 1.2».

**Qué falta.** Ninguna ruta `/api/admin*`, ni paquete `cuadre.admin`, ni tabla de KB, ni contrato de KB, ni pantallas. Tampoco existe una pantalla del administrador en `docs/cuadre-interfaz.html`: solo se reutilizan sus tokens y clases, y el patrón visual sale de las pantallas del gestor (`/cartera`, `/gestor`).

**Decisiones de la persona (2026-11-17).** (1) Alcance: cuentas **y** KB completa con contrato 1.2. (2) Cada documento guarda metadatos **y texto**. (3) El gestor se da de alta **solo por promoción**: la persona se registra como `usuario` y el administrador la promueve (D1); no hay creación de cuentas en Auth. (4) **Protección de último administrador en la base**.

**Decisiones vigentes** (no se reabren): ADR-0005 (rol de la base, no del JWT; el administrador no se modifica a sí mismo; cambios sensibles por funciones que escriben `activity_log`); ADR-0012 (la web no llama a modelos: la KB llega al agente por contrato HTTP y su respuesta es dato no confiable); ADR-0016 (sin trabajo tras la respuesta); CONF-003 abierto (esta spec no fija texto legal); DEP-03 (el corpus real lo aportan Jorge y después el administrador).

**Matiz sobre «último administrador».** Con la regla actual, quien llama es siempre un administrador activo distinto del objetivo, así que **un solo cambio no puede dejar cero administradores**. Lo que sí puede es una **carrera**: A degrada a B mientras B degrada a A; cada uno comprueba su propio rol antes de que el otro confirme y ambos terminan. La protección es, por tanto, un cerrojo y una segunda comprobación dentro de la función. **Corrección del hito 2 (2026-11-17):** con ese cerrojo, el que pierde la carrera ya no es administrador cuando entra y recibe `42501` (`403 forbidden`), no `last_admin`; `last_admin` (`private.ensure_admin_remains`) queda como **invariante defensivo** que hoy no se alcanza por ninguna ruta (no hay autogestión) y que se prueba directamente, por si una spec futura permite la autogestión.

**Decisiones que propone esta spec** (la persona las confirma o corrige antes del hito 2):

| ID | Decisión | Alternativa y coste |
|---|---|---|
| D-01 | **Listado de cuentas** por `SELECT` bajo RLS desde `cuadre.admin.repository` (sin función nueva): filtros `role` y `status`, búsqueda por correo (`ilike`, entrada escapada), orden `created_at desc, id desc`, cursor `(created_at, id)` y 50 por página. Solo `id, email, display_name, role, status, created_at` | Función `app.list_accounts`: otro punto SQL que mantener, sin ganancia de seguridad (la RLS ya acota) |
| D-02 | Rutas bajo `/api/admin/…`, solo rol `admin` (`require_role_detached`). La API admite los tres roles; la interfaz pide confirmación en dos pasos (patrón `RevokeAccess`) | |
| D-03 | **Último administrador**: `app.admin_set_role` y `app.admin_set_status` toman `pg_advisory_xact_lock` de una clave fija y **vuelven a comprobar** que quien llama sigue siendo administrador activo (si no, `42501`); tras el cambio, `private.ensure_admin_remains()` exige al menos un administrador activo y, si no, aborta con `last_admin`. Ante dos administradores que se degradan a la vez gana el primero en confirmar y el otro recibe `42501` | Solo `FOR UPDATE` del objetivo: no cubre a dos administradores que se degradan entre sí |
| D-04 | **KB versionada.** Un documento es un `document_key` con versiones numeradas. Estados `draft → published → retired`. Un borrador se edita y se descarta; **un publicado no se edita**: «Nueva versión» copia el último publicado o retirado en un borrador, y publicarlo retira el anterior en la misma transacción. Como mucho un borrador y un publicado por `document_key` | Editar en el sitio: pierde qué se citó en cada fecha |
| D-05 | **Tipos de documento**: `app_help` (ayuda de la app: sin URL) y `official` (AEAT, BOE u otro organismo: exige organismo, URL `https` y fecha de vigencia). Título ≤ 200, texto ≤ 50.000 caracteres, **máximo 200 documentos publicados**. Las reglas viven en Python puro y se repiten en CHECK y en las funciones | Un solo tipo: la ayuda de la app no tiene URL y rompería `CitationData` |
| D-06 | **Contrato C4**: `PUT /v1/knowledge` con la instantánea completa de lo publicado `{revision, documents[]}`; el agente indexa y devuelve `{revision, documents}`. Reemplazo total: una instantánea vacía vacía la KB del agente. La web comprueba que `revision` y el número de documentos coinciden | Envío por documento: estados parciales y orden de entrega que reconciliar |
| D-07 | **Sincronización**: la tabla `kb_sync` (fila única) guarda `revision`, `synced_revision`, `synced_at` y `last_error_code`. Publicar o retirar sube `revision` e **intenta** sincronizar dentro de la misma petición; si el agente falla, la publicación se mantiene y la pantalla muestra «Pendiente de sincronizar» con «Reintentar» | Revertir la publicación si falla el agente: acopla la edición a la disponibilidad del agente |
| D-08 | **Auditoría** en `activity_log` con categoría `account` y acciones `kb.document_saved`, `kb.document_published`, `kb.document_retired`, `kb.document_discarded` y `kb.synced`; `entity_type = 'kb_document'`. El `metadata` lleva `{document_key, version, kind}` y **nunca** el texto, el título ni la URL | Categoría nueva `knowledge`: cambia el enum y la política de W-001 |
| D-09 | **Fake del agente**: `FakeAgentsClient.sync_knowledge` guarda la última instantánea (para pruebas) y puede configurarse para fallar. `HttpAgentsClient` se activa con `AGENTS_BASE_URL` como el resto | |
| D-10 | Un ADR nuevo (0017) fija la sincronización de la KB, porque ADR-0005 y ADR-0012 aceptados no se editan. Hasta que cuadre-agents implemente `/v1/knowledge`, la integración real queda sin activar | |
| D-11 | **Revisión atrasada** (hito 3, ADR-0017): si llega una `revision` menor que la ya aplicada, el agente **no la aplica** y responde `409` (`AgentError`, `invalid_request`). Evita que dos sincronizaciones solapadas que llegan en orden inverso dejen al agente con la versión vieja mientras la web cree estar al día. La web no lo trata como fallo: la superó otra sincronización. Con la misma revisión repite sin cambios | Sin la regla, el agente aplicaría lo último que reciba, no lo más reciente. Un orden global de envío exigiría mantener un cerrojo durante la llamada HTTP |
| D-12 | **Estados HTTP de los errores** (hito 4): `kb_limit_reached` → `422`; `kb_wrong_state`, `cannot_modify_self` y `last_admin` → `409`; `kb_not_found` y `target_not_found` → `404`; `42501` → `403 forbidden`; `invalid_kb_document` → `422` con `fields`; `invalid_cursor` → `422`. `invalid_sync_revision` e `invalid_sync_error` son errores de construcción (no se alcanzan con la API) y salen como `500` | Mapear todo a `409`: el tope de documentos no es un conflicto de estado |
| D-13 | **Entrada suelta**: el cuerpo de `create_kb_document` y `update_kb_document` declara cada campo como «cualquier valor o ausente» y se ignoran los campos desconocidos, de modo que un tipo equivocado es un error **de campo** de las reglas puras (todos a la vez, con `fields`) y no un `validation_error` genérico de FastAPI | Tipos estrictos en el modelo: el primer error corta y el resto de campos no se ven |
| D-14 | **Flujo de publicar, retirar y sincronizar**: ① transacción corta que llama a `app.kb_publish` o `kb_retire` y confirma; ② otra que lee la instantánea; ③ **llamada al agente sin conexión de base de datos**; ④ otra con `app.kb_mark_synced(revisión enviada, código)`. Ningún `AgentsError` escapa: la publicación se mantiene y la respuesta lleva `sync.status = pending` con el código de `sync_error_code`. Ante un `409` del agente no se guarda error: se relee `kb_sync` y, si queda una revisión pendiente, se reenvía **una vez** con la instantánea nueva | Retener la conexión durante la llamada (hasta 45 s): agota el pool con pocas publicaciones a la vez |
| D-15 | **`list_kb_documents` devuelve como mucho 200 filas** (las más recientes), sin el texto. Las versiones retiradas se acumulan sin límite: las más antiguas quedan fuera de la lista y se alcanzan filtrando por estado. Paginarlas queda para otra spec | Paginar ya: más API y más pantalla para algo que con el uso previsto no llega a 200 |
| D-16 | **Cambiar rol** (hito 5, decidida por la persona el 2026-11-17): la confirmación de la fila lleva un selector «Nuevo rol» **sin valor por defecto** (solo los dos roles distintos del actual) y «Confirmar», desactivado hasta elegir; el **foco empieza en el selector**; «Cancelar» y `Escape` cierran y devuelven el foco al botón de origen. Suspender y Reactivar llevan el foco en «Confirmar» | Un solo botón con un rol ya puesto y el foco en «Confirmar»: es fácil dar el rol de administrador sin haberlo mirado; un botón por rol destino: hasta tres botones de rol más suspender en cada fila |
| D-17 | **Paginación por sustitución de página**, como `/gastos` y `/facturas`: «Ver más antiguas» es un enlace `?cursor=…` y «Volver a las más recientes» quita el cursor. Cuentas y actividad llevan cursores distintos (`cursor` y `actividad`). Un cursor manipulado (422) vuelve a la primera página | Acumular páginas en el cliente: más estado y, con filtros, más casos |
| D-18 | **Tabla en escritorio y tarjetas en móvil** con el patrón del proyecto (`min-[1280px]:`). Las dos vistas están en el DOM y una va `display:none`: el componente cliente de la fila sale dos veces, con ids propios y sin foco ni accesibilidad en la oculta. Limitación asumida: si se cambia el ancho a media confirmación, esa confirmación se pierde | Una sola estructura que cambie de forma con CSS: pierde la semántica de tabla |
| D-19 | **Menú y portada**: «Cuentas» apunta a `/admin/cuentas` y «Base de conocimiento» sigue como «Próximamente» hasta el hito 6. La portada `/admin` conserva «Base de conocimiento» en «Próximamente» y gana el enlace «Gestiona las cuentas». Sin «Inicio» en el menú del administrador | |
| D-20 | **Pantallas de la base de conocimiento** (hito 6, decidida por la persona el 2026-12-09): la lista con pestañas por estado en `/admin/conocimiento` (`?estado=` con `published`, `draft` o `retired`, por defecto «Publicados», que es lo que ve el asistente; sin contadores por pestaña, que costarían tres llamadas), «Nuevo documento» en `/admin/conocimiento/nuevo` y una página por documento en `/admin/conocimiento/[id]` con el formulario si es un borrador y el texto en solo lectura si no. Las pestañas son enlaces con `aria-current`, sin JavaScript | Todo en una sola página con desplegables: una página larga con hasta 200 documentos y un formulario de 50.000 caracteres dentro |
| D-21 | **«Guardar y publicar»** (decidida por la persona el 2026-12-09): el formulario del borrador lleva «Guardar borrador» y «Guardar y publicar». Publicar guarda primero (`PUT`) y, si el servidor lo acepta, publica (`POST …/publish`); si rechaza algo, no se publica nada y vuelven los errores y lo escrito. Pide confirmación en la misma página, con el foco en «Sí, guardar y publicar»; «Cancelar» y `Escape` la cierran y devuelven el foco al botón de origen, y ninguno cierra mientras la petición está en curso. Retirar y descartar también piden confirmación; «Nueva versión» no (no destruye nada). Un documento nuevo solo se crea: se publica desde su página, ya guardado. Si el guardado sale bien y la publicación falla, el borrador queda guardado y la pantalla lo dice | Un botón «Publicar» aparte sobre lo guardado: se podría publicar una versión vieja con una edición sin guardar delante |
| D-22 | **Resultado de la sincronización**: publicar y retirar terminan con una redirección a la página del documento con un aviso de una lista cerrada en `?aviso=` (`publicado`, `publicado-pendiente`, `retirado`, `retirado-pendiente`, y `creado`, `version` y `descartado` para las demás acciones), porque el formulario que lanzó la acción ya no está en pantalla. Un fallo del agente no es un error de la acción (la publicación se mantiene): el indicador de la lista y de cada documento dice «Pendiente de sincronizar» con el motivo de la lista cerrada de `last_error_code` y ofrece «Reintentar». El texto de un aviso no viene nunca de la dirección ni del servidor | Un estado en el cliente: se pierde al cambiar de pantalla; el texto que devuelve el servidor: es entrada no confiable |
| D-23 | **Qué campos se piden según el tipo**: el organismo y el enlace solo se enseñan para «Fuente oficial» y lo que no se ve no se envía; la vigencia, siempre (obligatoria en las oficiales, opcional en la ayuda). Es solo presentación: el servidor decide qué exige cada tipo y devuelve todos los errores a la vez. Los saltos de línea del texto se envían como `\n`: un formulario envía `\r\n` y el servidor no admite el retorno de carro (es un carácter de control), así que sin esto todo texto de más de una línea sería inválido | Enviar todos los campos siempre: el servidor rechazaría un organismo en una ayuda de la app |
| D-24 | **El texto como texto plano**: un documento publicado o retirado se enseña en solo lectura con `white-space: pre-wrap`, escapado por React, nunca como HTML ni Markdown. La dirección de la fuente es un enlace solo si es `https` (segunda barrera tras el servidor) y lleva `rel="noopener noreferrer"`; cualquier otra cosa se enseña como texto | Renderizar Markdown: el texto del administrador llegaría a la pantalla como marcado |
| D-25 | **El agente de E2E falla por marcador** (hito 7): el servidor de agentes de E2E atiende `PUT /v1/knowledge` como el real y como el simulado (reemplazo total, la misma revisión no cambia nada, una menor da `409`) y falla cuando el texto de un documento de la instantánea lleva `[[kb:unavailable]]` (503), `[[kb:rejected]]` (400) o `[[kb:invalid_ack]]` (200 con otro número de documentos), con `;times=N` para que solo fallen los `N` primeros intentos con ese documento. El contador es por id de documento, así que «Reintentar» recupera al agente sin tocar el servidor; con dos marcadores distintos manda el primero de la instantánea | Un interruptor global del servidor que cambia la prueba: con varios proyectos en paralelo ninguna sabría en qué estado está el agente |
| D-26 | **Cerrojo entre las pruebas que publican**: la base de conocimiento es global (una `kb_sync` y una instantánea con todo lo publicado), y dos pruebas que publican a la vez se verían los avisos de sincronización la una a la otra. `frontend/e2e/helpers/kb-lock.ts` toma un cerrojo del sistema de archivos (un directorio, que se crea de forma atómica) que sirve entre workers y proyectos; caduca a los 3 minutos. Solo lo piden las pruebas que publican o retiran (`kbExclusive`); las de borradores no. Publicar se comprueba a 1.440 px | Marcar las pruebas como seriales: no ordena proyectos distintos, y con 2 workers en el CI dos proyectos publicarían a la vez |
| D-27 | **Una cuenta nueva por prueba de cuentas**: las pruebas de cambiar rol y suspender trabajan con una cuenta de `usuario` creada por el formulario de registro (`member`), nunca con Alicia, Gina ni Adán, que comparten todos los workers. Las cuentas no se pueden borrar y quedan, como las de `gastosUser` | Usar a Alicia y devolverla a su rol al terminar: una prueba caída la dejaría suspendida o como gestora para todas las demás |

## 2. Objetivo

Que el administrador pueda, sin ver un solo dato financiero, (a) encontrar cualquier cuenta, promoverla a gestor, degradarla o suspenderla y reactivarla, con constancia de quién hizo qué y sin poder dejar la plataforma sin administradores; y (b) redactar, versionar, publicar y retirar los documentos que consulta el chatbot, y saber en cada momento si el agente tiene la última versión.

## 3. Alcance explícito

### 3.1 Base de datos
- Migración `20261117100000_admin_last_admin.sql`: reemplaza `app.admin_set_role` y `app.admin_set_status` con el cerrojo, la segunda comprobación del rol y `private.ensure_admin_remains` (D-03). Misma firma, mismos permisos.
- Migración `20261117100100_knowledge_base.sql`: `public.kb_documents` y `public.kb_sync`, RLS activada y forzada, restricciones con nombre y triggers que impiden cambiar un documento publicado salvo su paso a retirado (y borrar lo que no sea un borrador).
- Migración `20261117100200_knowledge_functions.sql`: las funciones `app.kb_save_draft`, `app.kb_new_version`, `app.kb_discard_draft`, `app.kb_publish`, `app.kb_retire` y `app.kb_mark_synced`. Entradas de ambas tablas en `backend/tests/rls/rls_matrix.yaml`.

### 3.2 Contrato
- `contracts/python/cuadre_contracts/knowledge.py` (`KnowledgeDocument`, `KnowledgeSnapshot`, `KnowledgeAck`), `/v1/knowledge` en `contracts/agents-api/v1/openapi.yaml`, ejemplos en `contracts/examples/knowledge/`, esquemas regenerados con `export_schemas.py`, `CHANGELOG.md` y `VERSION` 1.2.0.

### 3.3 Backend (FastAPI)
- `AgentsClient.sync_knowledge(snapshot)` en `cuadre.agents` (Fake y HTTP).
- Paquete `cuadre.admin`: reglas puras (validación del documento, estados, construcción de la instantánea), errores, modelos, repositorio con SQL explícito y servicio.
- `api/routes_admin.py` con las rutas de §5.3.

### 3.4 Frontend (Next.js)
- `/admin/cuentas` y `/admin/conocimiento`; menú del administrador con las dos entradas activas; portada `/admin` actualizada.

### 3.5 Pruebas
- `backend/tests/admin/` (API, servicio y reglas puras), `backend/tests/rls/test_kb.py` y ampliación de `test_admin.py` (carrera entre administradores), `backend/tests/agents/` (cliente de KB), unitarias del frontend y `frontend/e2e/admin.spec.ts`, más los ajustes de `roles.spec.ts` y `responsive.spec.ts`.

## 4. Alcance excluido

- **Alta directa de cuentas, invitación por correo de un gestor nuevo y baja física de cuentas** (RGPD, SPEC-W-017, bloqueada por CONF-004). La baja es `suspended`.
- **Acceso del administrador a datos financieros o de chat**, y soporte con consentimiento (D3, ADR-0005).
- **Indexación, *embeddings*, recuperación y citas**: son de `cuadre-agents`. La web no llama a modelos (ADR-0012).
- **Contenido real del corpus** (DEP-03) y texto legal definitivo del chatbot (CONF-003).
- Importar documentos desde una URL, subir PDF, edición colaborativa, programar publicaciones y comparar versiones.
- Cambiar el nombre, el correo o la contraseña de otra cuenta.
- Un administrador que se modifica a sí mismo, o que cambia su propio rol o estado (W-001).

## 5. Contrato de interfaces

### 5.1 Reglas
- **Rol y estado.** Roles `usuario`, `gestor`, `admin`; estados `active`, `suspended`. El objetivo nunca es quien llama (`cannot_modify_self`). Los cambios de cuentas se serializan con un cerrojo y, tras tomarlo, se vuelve a comprobar que quien llama sigue siendo administrador activo (`42501`); la plataforma nunca se queda sin un administrador activo (`last_admin`, invariante defensivo; D-03).
- **Efecto inmediato.** El cambio rige en la petición siguiente porque el rol se lee de la base. Un gestor degradado pierde el acceso a sus autónomos (`private.gestor_has_access` exige rol `gestor`); un suspendido recibe `403 account_suspended`.
- **Documento de KB** (reglas puras, todos los errores a la vez, con el campo):

| Campo | Regla |
|---|---|
| `kind` | `app_help` o `official` |
| `title` | 1 a 200 caracteres tras recortar |
| `body` | 1 a 50.000 caracteres; sin caracteres de control salvo salto de línea y tabulador |
| `publisher` | `official`: obligatorio, ≤ 120. `app_help`: vacío |
| `url` | `official`: obligatoria, `https`, ≤ 500, sin credenciales. `app_help`: vacía |
| `valid_as_of` | `official`: obligatoria, fecha ISO, no posterior a hoy en Madrid. `app_help`: opcional |

- **Máquina de estados.** `draft → published` (publicar), `published → retired` (retirar), `draft → (borrado)` (descartar), `published|retired → nuevo draft` (nueva versión). Cualquier otra transición es `kb_wrong_state`. Publicar el documento 201 da `kb_limit_reached`.
- **Revisión.** Cada publicación o retirada incrementa `kb_sync.revision` en la misma transacción. La instantánea enviada lleva esa revisión y **todos** los documentos `published`, ordenados por `document_key`.
- **Sincronización.** Éxito: `synced_revision = revision`, `synced_at` y `last_error_code = null`. Fallo: se guarda el código (`agents_unavailable`, `agents_rejected` o `agents_invalid_response`), `synced_revision` no cambia y la pantalla muestra «Pendiente». Reintentar es idempotente. Si la revisión cambia mientras se sincroniza, el resultado solo marca la revisión que se envió.
- **Texto de la KB.** Es contenido del administrador, no de un usuario: no lleva datos personales. La pantalla avisa «No pegues datos personales ni de clientes». Se trata como texto plano, nunca como HTML ni Markdown.
- **Registros.** `request_id`, `user_id`, ruta, código y duración. Nunca correo de otra persona, título, texto ni URL de un documento.

### 5.2 Base de datos
```sql
create table public.kb_documents (
  id           uuid primary key default gen_random_uuid(),
  document_key uuid not null,
  version      integer not null check (version >= 1),
  kind         text not null check (kind in ('app_help', 'official')),
  title        text not null,
  publisher    text,
  url          text,
  valid_as_of  date,
  body         text not null,
  status       text not null default 'draft' check (status in ('draft', 'published', 'retired')),
  created_by   uuid references public.profiles (id) on delete set null,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  published_at timestamptz,
  retired_at   timestamptz,
  unique (document_key, version)
  -- CHECK con nombre (title_shape, body_shape, kind_rules, status_dates, version_positive): longitudes, official exige publisher, url https y valid_as_of,
  -- app_help sin url, published_at con status published, retired_at con retired
);
create unique index kb_one_published_per_key on public.kb_documents (document_key) where status = 'published';
create unique index kb_one_draft_per_key     on public.kb_documents (document_key) where status = 'draft';

create table public.kb_sync (
  id               boolean primary key default true check (id),
  revision         bigint not null default 0 check (revision >= 0),
  synced_revision  bigint not null default 0 check (synced_revision between 0 and revision),
  synced_at        timestamptz,
  last_error_code  text,
  updated_by       uuid references public.profiles (id) on delete set null  -- quién publicó, retiró o sincronizó por última vez
);
```
**RLS.** Ambas tablas con RLS activada y forzada. `admin`: solo `SELECT`. `usuario` y `gestor`: ninguna política. **Nadie** escribe directamente (tampoco `service_role`): solo las funciones `app.*`, todas `SECURITY DEFINER` con `search_path = ''`, que comprueban `private.is_admin()` (`42501`) y escriben `activity_log` (D-08) en la misma transacción:

| Función | Efecto |
|---|---|
| `app.kb_save_draft(p_id uuid, p_values jsonb) → uuid` | Con `p_id` nulo crea un documento nuevo (clave nueva, versión 1); si no, actualiza ese borrador (la API trabaja con el id de la fila). `invalid_kb_document` con el primer campo que falla en el `DETAIL` |
| `app.kb_new_version(p_document_key uuid) → uuid` | Copia la última versión publicada o retirada en un borrador `version + 1` |
| `app.kb_discard_draft(p_id uuid)` | Borra un borrador |
| `app.kb_publish(p_id uuid) → bigint` | Publica el borrador, retira el publicado anterior, sube `revision` y devuelve la nueva |
| `app.kb_retire(p_id uuid) → bigint` | Retira un publicado y devuelve la nueva revisión |
| `app.kb_mark_synced(p_revision bigint, p_error text)` | Guarda el resultado de la sincronización de esa revisión |

Errores de las funciones: `kb_not_found`, `kb_wrong_state`, `kb_limit_reached`, `invalid_kb_document`; `42501` si no es administrador activo.

### 5.3 API HTTP (solo rol `admin`; `usuario` y `gestor` reciben `403 forbidden`)
| `operation_id` | Ruta | Respuesta |
|---|---|---|
| `list_accounts` | `GET /api/admin/accounts?role=&status=&q=&cursor=` | `{items: Account[], next_cursor}`; `Account = {id, email, display_name, role, status, created_at}` |
| `set_account_role` | `POST /api/admin/accounts/{id}/role` `{role}` | `Account`. `404 target_not_found`, `409 cannot_modify_self`, `403 forbidden` si quien llama dejó de ser administrador (también tras perder una carrera con otro administrador), `422` valor no válido |
| `set_account_status` | `POST /api/admin/accounts/{id}/status` `{status}` | `Account`. Mismos errores |
| `list_account_activity` | `GET /api/admin/activity?cursor=` | Últimos eventos de categoría `account` (acción, quién, sobre quién, cuándo, `metadata`); 50 por página |
| `list_kb_documents` | `GET /api/admin/knowledge?status=` | Como mucho 200 documentos, los más recientes (D-15), sin el texto: `{id, document_key, version, kind, title, publisher, valid_as_of, status, updated_at}` |
| `get_kb_document` | `GET /api/admin/knowledge/{id}` | Documento completo, con el texto |
| `create_kb_document` | `POST /api/admin/knowledge` | `201` borrador. `422 invalid_kb_document` con `fields` |
| `update_kb_document` | `PUT /api/admin/knowledge/{id}` | Borrador actualizado. `409 kb_wrong_state` si no es borrador |
| `create_kb_version` | `POST /api/admin/knowledge/{id}/new-version` | `201` borrador nuevo |
| `discard_kb_document` | `POST /api/admin/knowledge/{id}/discard` | `204` |
| `publish_kb_document` | `POST /api/admin/knowledge/{id}/publish` | `{document, sync}` |
| `retire_kb_document` | `POST /api/admin/knowledge/{id}/retire` | `{document, sync}` |
| `get_kb_sync` | `GET /api/admin/knowledge-sync` | `{revision, synced_revision, synced_at, last_error_code, status}`; `status` = `synced` o `pending` |
| `sync_knowledge` | `POST /api/admin/knowledge-sync` | El mismo objeto tras el intento. Un fallo del agente **no** es un error HTTP: `status = pending` y el código en `last_error_code` |

`sync` (en publicar y retirar) tiene la forma de `get_kb_sync`. Todas las respuestas llevan `Cache-Control: private, no-store`. Errores en `application/problem+json` con `code` estable y `detail` en español; los estados de cada código son los de D-12.

### 5.4 Contrato con cuadre-agents (C4, versión 1.2.0)
`PUT /v1/knowledge`, con la misma autenticación que C1 y C2.
```json
// petición
{ "revision": 7,
  "documents": [
    { "id": "…uuid del document_key…", "version": 2, "kind": "official",
      "title": "…", "publisher": "AEAT", "url": "https://…", "valid_as_of": "2026-10-01",
      "body": "…" } ] }
// respuesta 200
{ "revision": 7, "documents": 1 }
```
Los campos nuevos son opcionales (cambio compatible dentro de 1.x). Reglas del contrato (OpenAPI `sync_knowledge`, `contracts/CHANGELOG.md` 1.2.0, ADR-0017):
- **Reemplazo total e idempotente por `revision`.** Una instantánea con `documents: []` vacía la base del agente. Repetir la misma revisión no cambia nada, así que el cliente reintenta con seguridad (un reintento acotado ante 502, 429 con `Retry-After` y conexión rechazada; un tiempo agotado no se reintenta).
- **Revisión atrasada (D-11).** Una `revision` menor que la ya aplicada recibe `409` y no se aplica.
- **Errores del agente.** `400` (instantánea no válida), `409`, `401`, `422`, `429`, `502` y `5xx`, con el mismo `AgentError` de C1. El mensaje del agente nunca llega a la web ni a un registro.
- **Respuesta no confiable.** La web **valida** la respuesta de forma estricta: `revision` y `documents` deben coincidir con lo enviado (`check_ack`), y cualquier otra forma, o cuerpo de más de 1 MiB, cuenta como `agents_invalid_response`. `injection_suspected` no aplica: el texto lo escribe el administrador.
- **Tope del contrato.** Como mucho 200 documentos de hasta 50.000 caracteres; los `id` no se repiten; `official` lleva organismo, URL `https` y vigencia, y `app_help` no (lo garantiza la web antes de enviar, no el esquema).
- **Traducción a `kb_sync.last_error_code`** (`sync_error_code`, sin ampliar `FailureCode`, que está atado a `documents.error_code`): `invalid_response` → `agents_invalid_response`; `400`, `413`, `415` o `422` → `agents_rejected`; todo lo demás (red, tiempo, `5xx`, `429`, credencial) → `agents_unavailable`. El `409` se reconoce con `is_stale_revision` y no se guarda como error.

### 5.5 Backend
`cuadre.admin` con reglas puras (validación del documento, máquina de estados, construcción de la instantánea) en módulos declarados `PURE` en su prueba de frontera; el repositorio y el servicio son `IMPURE`. El servicio abre `user_transaction` con la identidad del administrador, traduce `psycopg.Error` con `translate_db_error` y **no** mantiene la conexión abierta durante la llamada al agente (se lee la instantánea, se suelta la conexión, se llama y se abre otra transacción corta para `kb_mark_synced`).

### 5.6 Frontend
- **`/admin/cuentas`**: filtros por rol y estado, búsqueda por correo, tabla en escritorio y tarjetas en móvil; cada fila con rol y estado en texto, «Cambiar rol» y «Suspender» o «Reactivar» con confirmación en dos pasos y foco gestionado; la propia fila del administrador sin acciones; «Ver más» por cursor; panel «Cambios recientes» con los eventos de `list_account_activity`. Aviso fijo: «No ves datos financieros de nadie».
- **`/admin/conocimiento`**: lista por estado con pestañas, formulario de borrador (tipo, título, organismo, URL, vigencia, texto) con errores junto al campo y resumen de errores, acciones «Publicar», «Retirar», «Nueva versión» y «Descartar», e indicador de sincronización («Sincronizado» o «Pendiente de sincronizar», con «Reintentar»). El texto se muestra como texto plano.
- Menú del administrador: «Cuentas» y «Base de conocimiento» activas. Tokens del prototipo, foco visible, etiquetas en cada campo y sin scroll horizontal a 390 y 1.440 px. Las lecturas son Server Components y las escrituras Server Actions que solo reenvían a la API.

## 6. Restricciones técnicas
- Sin llamadas a APIs de modelos ni SDKs en este repositorio. La web envía texto al agente solo por C4 y trata su respuesta como dato no confiable.
- La service key no se usa: todo va con `user_transaction` y la identidad del administrador.
- Sin `float`; fechas con `today_in_madrid` y reloj inyectado; el administrador no ve importes de nadie (ADR-0005).
- Toda tabla nueva con RLS activada y forzada en su propia migración y registrada en `rls_matrix.yaml`; las reglas críticas (último administrador, inmutabilidad de lo publicado, una versión publicada por documento) van en triggers, índices o funciones, no solo en la API.
- No se editan a mano los esquemas generados (`contracts/**/schemas`, `backend/openapi.json`, `frontend/src/api/schema.d.ts`).
- Sin trabajo tras la respuesta (ADR-0016): la sincronización ocurre dentro de la petición, con el presupuesto de tiempo del cliente de agentes.
- Datos solo sintéticos; el seed no incluye documentos de KB reales.

## 7. Criterios de aceptación (Given-When-Then)

**AC-01 · Listado.** *Given* el administrador y cuentas de los tres roles; *When* pide `GET /api/admin/accounts`; *Then* recibe solo id, correo, nombre, rol, estado y alta, ordenadas de más nuevas a más antiguas, con cursor estable, y los filtros `role`, `status` y `q` se combinan.

**AC-02 · Búsqueda segura.** *Given* un `q` con `%`, `_` o comillas; *Then* se trata como texto literal y no ensancha ni rompe la consulta.

**AC-03 · Sin datos financieros.** *Given* el administrador; *Then* no lee `business_profiles`, `clients`, `invoices`, `expenses`, `documents`, `chat_*`, `gestor_access` ni `gestor_notes`, y ninguna ruta ni pantalla de administración muestra un importe.

**AC-04 · Solo administrador.** *Given* un usuario, un gestor, un administrador suspendido y una petición sin sesión; *Then* las rutas de §5.3 responden `403 forbidden`, `403 forbidden`, `403 account_suspended` y `401`.

**AC-05 · Cambiar rol.** *Given* una cuenta `usuario`; *When* el administrador la pasa a `gestor`; *Then* la respuesta lo refleja, `activity_log` recibe `account.role_changed` con `{from, to}` y la cuenta actúa como gestor en su siguiente petición.

**AC-06 · Degradar a un gestor.** *Given* un gestor con acceso activo a un autónomo; *When* se le pasa a `usuario`; *Then* en su siguiente petición no ve la cartera ni al autónomo.

**AC-07 · Suspender y reactivar.** *Given* una cuenta activa; *When* se suspende; *Then* su siguiente petición da `403 account_suspended` y se cierra su sesión; *When* se reactiva; *Then* vuelve a entrar. Cada cambio queda en `activity_log`.

**AC-08 · Sobre uno mismo.** *Given* el administrador; *When* cambia su propio rol o estado; *Then* `409 cannot_modify_self` y no se escribe nada.

**AC-09 · Objetivo inexistente.** *Given* un id que no existe; *Then* `404 target_not_found`.

**AC-10 · Último administrador (carrera).** *Given* dos administradores A y B; *When* A degrada o suspende a B **a la vez** que B hace lo mismo con A; *Then* gana la operación que confirma primero y la otra, que ya no viene de un administrador, recibe `42501` (`403 forbidden` por la API); nunca terminan las dos. *And* `private.ensure_admin_remains()` aborta con `last_admin` si una transacción dejara cero administradores activos (invariante defensivo, que hoy ninguna ruta alcanza), y no es ejecutable por la aplicación.

**AC-11 · Confirmación en la pantalla.** *Given* `/admin/cuentas`; *When* el administrador pulsa «Cambiar rol» o «Suspender»; *Then* aparece una confirmación en la misma fila; «Cambiar rol» lleva un selector «Nuevo rol» sin valor por defecto y «Confirmar» desactivado hasta elegir, con el **foco en el selector** (D-16), y «Suspender» o «Reactivar» llevan el **foco en «Confirmar»**; «Cancelar» o `Escape` la cierran y devuelven el foco al botón de origen; no se usan diálogos del navegador; la fila del propio administrador no ofrece acciones.

**AC-12 · Documento válido.** *Given* un documento `official` con organismo, URL `https`, vigencia y texto; *When* se crea; *Then* `201` borrador versión 1; un `app_help` sin URL también se crea.

**AC-13 · Documento no válido.** *Given* un `official` sin organismo, con URL `http://` y vigencia futura, y un título de 201 caracteres; *Then* `422 invalid_kb_document` con **todos** los campos fallidos; y la base lo rechaza igual si se llama a la función directamente.

**AC-14 · Publicar.** *Given* un borrador válido; *When* se publica; *Then* pasa a `published` con `published_at`, `kb_sync.revision` sube en uno y se intenta la sincronización.

**AC-15 · Publicado inmutable.** *Given* un documento publicado; *When* se intenta `PUT` o un `UPDATE` directo de su texto; *Then* `409 kb_wrong_state` y la base lo impide aunque se salte la API.

**AC-16 · Nueva versión.** *Given* un publicado versión 1; *When* se pide «Nueva versión» y se publica el borrador versión 2; *Then* la versión 1 pasa a `retired` en la misma transacción y hay una sola publicada por `document_key`; una segunda «Nueva versión» con un borrador abierto da `409 kb_wrong_state`.

**AC-17 · Retirar y descartar.** *Given* un publicado; *When* se retira; *Then* sale de la instantánea y la revisión sube. *Given* un borrador; *When* se descarta; *Then* desaparece y no cambia la revisión. Descartar un publicado da `409 kb_wrong_state`.

**AC-18 · Límite.** *Given* 200 documentos publicados; *When* se publica otro; *Then* `422 kb_limit_reached` y no cambia nada.

**AC-19 · Sincronización correcta.** *Given* un agente que acepta; *When* se publica; *Then* el agente recibe la instantánea con todos los publicados y la revisión, `synced_revision = revision` y `get_kb_sync` devuelve `synced`.

**AC-20 · Sincronización fallida.** *Given* un agente caído, que rechaza o que responde con una `revision` distinta, un número de documentos distinto o un cuerpo que no es el contrato; *When* se publica; *Then* la publicación **se mantiene**, la respuesta lleva `status = pending` con el código (`agents_unavailable`, `agents_rejected` o `agents_invalid_response`) y el administrador ve «Pendiente de sincronizar».

**AC-21 · Reintento.** *Given* el estado del AC-20 y el agente recuperado; *When* se llama a `sync_knowledge` una o dos veces; *Then* queda `synced` y el segundo intento no cambia nada. Si la revisión subió durante el envío, solo se marca la que se envió. *And* si el agente responde `409` (revisión atrasada), no se guarda ningún error: la web relee `kb_sync` y, si sigue habiendo una revisión pendiente, la envía.

**AC-22 · Auditoría sin contenido.** *Given* cualquier operación de KB; *Then* `activity_log` recibe la acción de D-08 con `actor_role = 'admin'` y un `metadata` que **no** contiene título, texto, organismo ni URL; el administrador la lee, el usuario y el gestor no.

**AC-23 · Aislamiento de la KB (NFR-06).** *Given* un usuario y un gestor; *Then* no leen ni escriben `kb_documents` ni `kb_sync`, y ninguna respuesta de las rutas de usuario o de gestor la incluye; nadie (tampoco `service_role`) escribe las tablas fuera de las funciones.

**AC-24 · Contrato.** *Given* el contrato 1.2.0; *Then* `export_schemas.py --check` y `validate_examples.py` terminan con código 0, los ejemplos de `contracts/examples/knowledge/` validan, `CHANGELOG.md` y `VERSION` están al día y `FakeAgentsClient` y `HttpAgentsClient` cumplen el mismo Protocol, incluida la validación estricta de la respuesta: ante el mismo ack incoherente, el mismo `invalid_response`. El simulado se porta como el agente real (aplica la instantánea, repite la misma revisión y rechaza con `409` una menor).

**AC-25 · Pantallas.** *Given* el administrador en `/admin/cuentas` y `/admin/conocimiento`; *Then* ve el menú con las dos entradas activas, puede completar los flujos de los AC-05, 07, 12 a 17 y 21, los errores salen junto al campo, todos los campos tienen etiqueta, no hay errores de consola ni scroll horizontal a 390 y 1.440 px, y el usuario y el gestor que abren esas rutas llegan a `/403`.

## 8. Criterios de verificación ejecutables

### 8.1 Requisitos previos
Los de SPEC-W-010 §8.1: pila de Supabase en marcha, puertos 3100 (`E2E_WEB_PORT`), 8000 y 8765 libres, sin red y con datos sintéticos; memoria libre suficiente para los E2E (1 worker) y ninguna tarea mía anterior viva.

### 8.2 Secuencia (desde la raíz; todos terminan con código 0)

```powershell
pip install -r contracts/requirements.txt ; pip install -e contracts/python ; pip install -e "backend[dev]"
python contracts/tools/export_schemas.py --check ; python contracts/tools/validate_examples.py   # AC-24
npx supabase db reset                                              # aplica las dos migraciones nuevas
pytest backend/tests/rls -m rls -q                                 # AC-03, AC-10, AC-15, AC-23
pytest backend/tests/admin backend/tests/agents -q                 # resto de criterios de backend
pytest backend/tests -m "not rls" -q
ruff check backend ; ruff format --check backend
python backend/scripts/export_openapi.py --check
npm --prefix frontend run gen:api -- --check
npm --prefix frontend run lint ; npm --prefix frontend run typecheck ; npm --prefix frontend run test:unit
npm --prefix frontend run build ; npm --prefix frontend run check:bundle
E2E_WEB_PORT=3100 npm --prefix frontend exec -- playwright test e2e/admin.spec.ts e2e/roles.spec.ts e2e/responsive.spec.ts --workers=1   # AC-11 y AC-25
```

**Comando único de la spec** (el de `tasks.json`): `pytest backend/tests/admin backend/tests/rls`, además de `pytest backend/tests/agents`, la comprobación de contratos y el E2E.

### 8.3 Correspondencia criterio → prueba

| Criterio | Prueba |
|---|---|
| AC-01, AC-02, AC-04 | `backend/tests/admin/test_accounts_api.py`; AC-04 también `frontend/e2e/admin.spec.ts` (el autónomo, el gestor y la petición sin sesión) |
| AC-03, AC-23 | `backend/tests/rls/test_admin.py`, `test_kb.py` y `test_rls_guard.py` (matriz) |
| AC-05, AC-06, AC-07, AC-08, AC-09 | `backend/tests/admin/test_accounts_api.py` y `backend/tests/rls/test_admin.py`; AC-05 y AC-07 también `frontend/e2e/admin.spec.ts` (promover a gestor y entrar en `/cartera`, suspender con el aviso de sesión cerrada, reactivar y volver a entrar) |
| AC-10 | `backend/tests/rls/test_admin.py` (dos conexiones y cerrojo; invariante `ensure_admin_remains`) y `backend/tests/admin/test_accounts_api.py` (el `42501` sale como `403 forbidden`) |
| AC-11 | `frontend/e2e/admin.spec.ts` (selector con el foco, «Confirmar» desactivado hasta elegir, foco en «Confirmar» al suspender, `Escape` y «Cancelar», fila propia sin acciones y ningún diálogo del navegador) y `frontend/src/lib/admin.test.ts` (textos y lista de roles) |
| AC-12, AC-13 | `backend/tests/admin/test_kb_rules.py` (puro), `test_kb_rules_parity.py`, `test_kb_api.py` y `backend/tests/rls/test_kb.py`; en pantalla, `frontend/e2e/admin.spec.ts`, `frontend/src/lib/kb.test.ts` y `problems.test.ts` |
| AC-14 a AC-18 | `backend/tests/admin/test_kb_api.py`, `test_kb_state.py` (puro) y `backend/tests/rls/test_kb.py`; AC-14 a AC-17 también `frontend/e2e/admin.spec.ts` (publicar, texto plano, nueva versión que retira la anterior, retirar y descartar). AC-18 solo en backend |
| AC-19, AC-20, AC-21 | `backend/tests/admin/test_kb_sync.py`, `backend/tests/agents/test_knowledge_client.py` y `test_e2e_server.py` (el servidor de agentes de E2E); en pantalla, `frontend/e2e/admin.spec.ts` (los tres fallos del agente, «Reintentar» y retirar con el agente caído) |
| AC-22 | `backend/tests/rls/test_kb.py` y `backend/tests/admin/test_kb_audit.py` |
| AC-24 | `contracts/tools/export_schemas.py --check`, `validate_examples.py`, `backend/tests/agents/test_knowledge_client.py` y la paridad del simulado con el servidor de E2E en `test_e2e_server.py` |
| AC-25 | `frontend/e2e/admin.spec.ts`, `roles.spec.ts` y `responsive.spec.ts` (Chromium, Firefox y WebKit; 390 y 1.440 px) |

### 8.4 Definición de hecho
La secuencia termina con código 0 en local y en CI; `pytest backend/tests/rls -m rls` pasa; `tasks.json` actualizado; ADR-0005 y ADR-0017 enlazados; contrato 1.2.0 avisado a cuadre-agents en el `CHANGELOG`; sin secretos ni datos reales.

## Anexo A · Orden de implementación (un commit por hito)

1. Spec y `tasks.json`. **Hecho** (2026-11-17).
2. Migraciones (último administrador y KB), RLS, matriz y pruebas de SQL. **Hecho** (2026-11-17, B.1).
3. Contrato 1.2.0 y `AgentsClient.sync_knowledge` (Fake y HTTP). ADR-0017. **Hecho** (2026-11-17, B.2).
4. Paquete `cuadre.admin`, rutas, OpenAPI y cliente regenerados. **Hecho** (2026-11-17, B.3; D-12 a D-15 confirmadas por la persona).
5. Frontend de cuentas, menú y portada. **Hecho** (2026-12-09, B.4; D-16 decidida por la persona el 2026-11-17).
6. Frontend de la base de conocimiento. **Hecho** (2026-12-09, B.5; D-20 a D-24; D-20 y D-21 decididas por la persona).
7. E2E, mutaciones, matriz criterio→prueba y cierre. **Hecho** (2026-12-09, B.6; D-25 a D-27). CI de GitHub en verde (run 48315264632 sobre 099bab9, cinco trabajos, PR #3): la spec queda `hecha`.

## Anexo B · Decisiones que esta spec deja a la implementación

- Valores exactos de los códigos de error nuevos y su texto en español, y los verbos que falten en `test_operation_ids.py` (`publish`, `retire`, `sync`), con comentario de spec.
- Clave del cerrojo advisory de administradores y forma de la comprobación posterior al bloqueo.
- Forma del cursor del listado (opaco, sin firma, como en `list_documents`).
- Dependencia externa abierta: cuadre-agents debe implementar `PUT /v1/knowledge`; hasta entonces `HttpAgentsClient.sync_knowledge` no se activa en producción sin `AGENTS_BASE_URL`.

### B.1 Hito 2 · Base de datos · 2026-11-17

- **Tres migraciones** (no dos, como el chat: tablas y funciones aparte): `20261117100000_admin_last_admin.sql`, `20261117100100_knowledge_base.sql` y `20261117100200_knowledge_functions.sql`. `npx supabase db reset` las aplica desde cero.
- **Corrección de D-03 y AC-10.** Con el cerrojo asesor y la segunda comprobación del rol, el administrador que pierde la carrera recibe `42501` (`403` por la API), no `last_admin`: quien llama es siempre un administrador activo distinto del objetivo, así que ningún cambio suelto deja cero administradores. `private.ensure_admin_remains()` queda como invariante defensivo (se prueba directamente en una transacción que se deshace; la aplicación no puede ejecutarlo). La prueba de la carrera usa dos conexiones y **falla con la versión anterior de las funciones** (sin cerrojo quedan las dos cuentas degradadas).
- **Pruebas sin aislamiento.** La base de pruebas no se limpia entre tests (cada test crea cinco cuentas que no se borran): por eso la carrera no necesita suspender a los demás administradores y toda prueba de KB que escribe corre en una transacción de la conexión de administrador que siempre se deshace, con `SET LOCAL ROLE` y las claims de cada persona (un punto de guardado por llamada y `RESET ROLE` explícito). Si no, los publicados confirmados romperían el tope de 200 de las pruebas siguientes.
- **Matriz de RLS.** Las tablas de KB no tienen dueño: `kb_documents` usa `created_by` y `kb_sync` usa `updated_by` como `owner_column`. `test_rls_roles.py` entiende dos expectativas nuevas para el administrador: `seeded` (al menos las filas sembradas de alicia y beto) y `any` (sin comprobar el conjunto; solo se compara exacto lo que ven los demás, que es nada). `kind: config`; ningún código lee `kind`.
- **Restricciones.** Se quitaron `kind_values` y `status_values` (redundantes: `kind_rules` y `status_dates` ya limitan los valores y Postgres informa solo de la primera que salta). `kb_documents.created_by` pasa a `NULL` si se borra la cuenta del administrador y el trigger deja pasar solo ese cambio, también en un publicado (probado borrando el perfil). `kb_new_version` ya no comprueba aparte «hay un borrador abierto»: un borrador siempre es la última versión y el índice `kb_one_draft_per_key` lo respalda.
- **Resultados.** 47 pruebas nuevas en `test_kb.py`, 6 nuevas en `test_admin.py` (12 en total) y 28 de la matriz (guarda de privilegios y roles para las dos tablas): 81 nuevas. RLS: 1.999 correctas; no RLS: 4.974 correctas; `ruff check`, `ruff format --check` y `export_openapi.py --check` en verde (no hay rutas nuevas).
- **Mutaciones del SQL** (74, aplicadas a la base local con la migración original restaurada tras cada una): 71 detectadas y 3 que sobreviven. Dos son **equivalentes por diseño** (quitar `ensure_admin_remains()` de `admin_set_role` o de `admin_set_status`: ninguna ruta lo alcanza). La tercera es un **límite conocido**: quitar el bloqueo temprano de `kb_sync` en `kb_publish` solo se notaría con dos publicaciones simultáneas con 199 publicados confirmados, que la base de pruebas no puede sembrar (un publicado no se borra); sin él, la revisión y el tope siguen protegidos por el `update` posterior de `kb_sync`, pero el tope podría contarse mal bajo concurrencia exacta. Los supervivientes iniciales útiles (retirar un publicado cambiando su texto; abrir una versión nueva con un borrador abierto) pasaron a detectarse con una prueba y con la simplificación de arriba.

### B.2 Hito 3 · Contrato C4 (1.2.0) y `sync_knowledge` · 2026-11-17

- **Contrato 1.2.0** (`contracts/`): `python/cuadre_contracts/knowledge.py` (`KnowledgeKind`, `KnowledgeDocument`, `KnowledgeSnapshot` con tope de 200 documentos y `KnowledgeAck`), `PUT /v1/knowledge` en `agents-api/v1/openapi.yaml` (`sync_knowledge`; errores 400, 401, 409, 422, 429 y 502), esquemas `knowledge_request` y `knowledge_response` generados con `export_schemas.py` (9 en total; los otros siete solo cambian `x-contract-version`), seis ejemplos en `examples/knowledge/`, `CHANGELOG.md` con la acción para cuadre-agents y la regla del 409, y la versión subida en los tres sitios que exige `test_contracts_dependency` (`VERSION`, `contracts/python/pyproject.toml` y el pin de `backend/pyproject.toml`) con `pip install -e` repetido. El error reutiliza `AgentError` (`invalid_request`); no se añade ningún valor al enum. `validate_examples.py` gana `check_knowledge()` (cada respuesta repite la revisión y los documentos de su petición, ids únicos, `official` completo, hay una instantánea vacía y una con los dos tipos, y el OpenAPI declara la operación con sus respuestas 200, 400, 401 y 409): 55 documentos validados.
- **Decisión nueva D-11** (revisión atrasada, `409`), propuesta con el plan y recogida en la spec, el OpenAPI, el `CHANGELOG` y el ADR-0017.
- **Cliente.** `AgentsClient.sync_knowledge(snapshot, *, request_id) -> KnowledgeAck` en el Protocol, el Fake y el cliente HTTP. En `http.py`, el bucle de envío y reintento de C1 pasa a `_exchange(method, endpoint, body, request_id, event)`, compartido con C4, y `_post`, `_retrying` y `_failed` reciben método, ruta y nombre de evento con los valores de C1 por defecto: **C1 y el chat no cambian de comportamiento** (las 568 pruebas de `agents` anteriores siguen intactas). C4 usa `PUT`, las mismas cinco cabeceras exactas, el mismo presupuesto de 45 s con un reintento acotado (502, 429 con `Retry-After`, conexión rechazada; un tiempo agotado y un 409 no se reintentan), lectura de ≤ 1 MiB y `KnowledgeAck` en modo estricto. Los registros se llaman `agents_knowledge` y `agents_knowledge_retry` y llevan solo códigos, cifras y el identificador de la petición, nunca título, texto ni URL.
- **`cuadre.agents.knowledge`** (puro): `check_ack` (la respuesta debe repetir la revisión y el número de documentos enviados; si no, `invalid_response` con estado 200), `is_stale_revision` (409) y `sync_error_code`, que traduce un `AgentsError` a los tres códigos de `kb_sync.last_error_code` **sin ampliar `FailureCode`** (atado a `documents.error_code`): `invalid_response` → `agents_invalid_response`; `400`, `413`, `415` o `422` → `agents_rejected` (la spec decía solo 400 y 422: 413 y 415 también son «tu petición no vale»); todo lo demás → `agents_unavailable`. El 409 conserva su `http_status` y no se traduce a ningún código.
- **El simulado se porta como el agente real** (más allá de la spec): sin guion aplica la instantánea, responde con su revisión y su número de documentos, repite sin cambios la misma revisión y rechaza con 409 una menor; con un guion sirve respuestas y errores en orden y **pasa los acks por `check_ack`**, de modo que ante el mismo ack incoherente Fake y Http lanzan el mismo `invalid_response`. Guarda `knowledge_calls` (acotado a 50), `knowledge_applied` y `last_knowledge`. `main.py` y `selection.py` no cambian.
- **Nota:** el cuerpo se serializa con `model_dump_json()`, así que una URL sin ruta (`https://www.boe.es`) viaja normalizada con una barra final; las URLs con ruta no cambian. La web guarda la original.
- **Resultados.** 105 pruebas nuevas en `backend/tests/agents/test_knowledge_client.py` (modelos y esquemas; cable exacto; ruta con prefijo; solo la clave de agentes; proxies; mapeo de estados y de `sync_error_code`; reintentos y `Retry-After`; presupuesto; 14 respuestas mal formadas y 5 acks incoherentes; tope de 1 MiB; campos desconocidos; registros sin datos y por evento; `check_ack`; el Fake con y sin guion; paridad con los ejemplos). `pytest backend/tests -m "not rls"`: 5.079 correctas (4.974 + 105); `ruff check`, `ruff format --check`, `export_schemas.py --check`, `validate_examples.py` y `export_openapi.py --check` en verde. Sin cambios de SQL ni de frontend: las pruebas de RLS no se repitieron.
- **Mutaciones** (51, sobre el Python nuevo y el contrato; archivos restaurados tras cada una): **51 detectadas y ninguna superviviente.** Tres sobrevivieron al primer pase y cada una pidió una prueba: el nombre del evento de registro de una respuesta no válida, un 409 **con** `Retry-After` (sin la cabecera la mutación era equivalente) y que el Fake devuelva una copia del ack del guion; otras ocho no se aplicaron por patrones de texto mal escritos y se repitieron.
- **Dependencia externa abierta:** cuadre-agents debe implementar `PUT /v1/knowledge` con la regla del 409 (anotado en `contracts/CHANGELOG.md` 1.2.0). Hasta entonces la web solo funciona con su cliente simulado. El servidor de agentes de E2E (`backend/tests/agents/e2e_server.py`) no atiende `PUT /v1/knowledge` todavía (responde 501): se amplía en el hito 7 junto a `admin.spec.ts`.

### B.3 Hito 4 · Paquete `cuadre.admin` y rutas `/api/admin/*` · 2026-11-17

- **Paquete `backend/src/cuadre/admin/`.** Puros: `limits`, `types`, `kb_rules` (`validate_kb_document(raw, today)`: todos los errores a la vez en el orden de la pantalla, mensajes que nunca repiten el valor), `kb_state` (transiciones y `sync_status`), `snapshot` (instantánea ordenada por `document_key`, sin Pydantic) y `search` (`escape_like`, `like_pattern`). No puros: `errors`, `models`, `cursor` (opaco y sin firma, de `(created_at, id)`), `repository` (SQL explícito y `translate_db_error`) y `service`. `tests/rules/test_admin_boundary.py` declara cada módulo como puro o no y vigila que solo `service.py` importe `cuadre.agents` y solo `service.py` y `repository.py` toquen la base de datos.
- **14 rutas** en `api/routes_admin.py` (`require_role_detached("admin")`, `Cache-Control: private, no-store`), registradas en `main.py`, y los verbos `publish`, `retire` y `sync` en `test_operation_ids.py`. `backend/openapi.json` y `frontend/src/api/schema.d.ts` regenerados: el cambio es **solo aditivo** (11 rutas y 11 esquemas nuevos; ninguna ruta ni esquema anterior cambia, comprobado comparando los dos JSON).
- **D-12 a D-15** confirmadas por la persona el 2026-11-17 y aplicadas tal cual. El flujo de D-14 está en `AdminService._synchronize`: transacción corta que publica o retira, otra que lee la revisión y luego los documentos, llamada al agente **sin conexión de base de datos** (una prueba mira el pool desde dentro de la llamada al agente), y otra que anota `kb_mark_synced`; el `409` se relee y se reenvía una vez; ningún `AgentsError` escapa. La revisión se lee antes que los documentos: si una publicación se confirma entre las dos lecturas, el contenido es más nuevo que su etiqueta y la siguiente sincronización lo corrige; al revés, la etiqueta mentiría.
- **Decisiones de implementación que la spec dejaba abiertas:**
  - Los modelos de actividad se llaman `AccountActivityEntry` y `AccountActivityPage`: con `ActivityEntry` y `ActivityPage` chocaban con los del gestor y FastAPI habría renombrado los de los dos en el OpenAPI (y con ellos el cliente TypeScript del gestor).
  - `KbDocumentInput` declara cada campo como `Any` (en TypeScript, `unknown`): un tipo equivocado es un error de campo de las reglas puras (D-13) y no un `validation_error` genérico. Un cuerpo que no es un objeto sí es un `validation_error` de FastAPI.
  - **Defensa añadida:** al guardar, el documento también se valida contra el modelo del contrato C4 (`KnowledgeDocument`). Hay URLs que pasan la regla y el SQL (`https`, sin espacios ni usuario) pero que el contrato rechaza (`https://www.boe.es:99999/ley`, `https://:80/x`); sin esa comprobación el error saltaría al publicar, ya confirmada la publicación, como un 500. Ahora se rechaza al guardar con el campo `url`.
  - `update_kb_document` juzga el estado **antes** que el contenido (un publicado con un cuerpo no válido da `409`, no `422`). Las comprobaciones de estado de `create_kb_version` y `discard_kb_document` son redundantes con la función SQL (mismo `409`): se conservan por coherencia con la máquina de estados.
  - La consulta de actividad filtra explícitamente `category = 'account'`: la RLS deja al administrador leer también las filas **propias** de cualquier categoría (política de dueño y de actor), así que sin el filtro vería, por ejemplo, un evento de datos cuyo dueño fuera él. Lo cubre una prueba que inserta ese evento.
  - Las reglas puras copian el comportamiento de `app.kb_save_draft` incluidos sus detalles: `btrim` solo quita espacios (un tabulador en el título es un carácter de control), el texto no se recorta y uno solo de saltos de línea pasa. **`test_kb_rules_parity.py` compara las dos con 70 casos** (los de `rls/test_kb.py` y bordes: NBSP, emojis, cifras de ancho completo, 29 de febrero, hoy y mañana en Madrid, formatos ISO alternativos que `date.fromisoformat` admitiría): el primer campo que señalan es el mismo, y lo que uno da por bueno lo da el otro. Única diferencia deliberada: el NUL cuenta como control en Python (la base ni llega a verlo).
  - `list_account_activity` une con `profiles` para dar el correo de quien actuó y de la cuenta afectada (el administrador lee todos los perfiles).
- **Pruebas** (`backend/tests/admin/`, 369, más 7 de la frontera): reglas puras, estados, búsqueda, instantánea, traducción de errores y cursor; API de cuentas (filtros, cursor por tres páginas, búsqueda literal, los cuatro actores sin permiso, efecto inmediato al degradar a un gestor o suspender, `cannot_modify_self`, el administrador degradado recibe 403, actividad); API de documentos (todo el ciclo, `422` con todos los campos y con tipos equivocados, el tope de 200 con filas de relleno); sincronización con un agente controlable por callback (fallos de los tres tipos, reintento idempotente, 409 con un solo reenvío, revisión que sube durante el envío, conexión no retenida, fallo inesperado = 500 con la publicación intacta); auditoría y registros sin contenido; contrato OpenAPI de las 14 operaciones. Aprendizajes de aislamiento: la base de pruebas no se limpia entre tests, así que cada prueba que publica retira lo publicado al terminar, el relleno del tope se borra con un `session_replication_role` que solo vale para esa conexión y las pruebas de paginación crean las cuentas que necesitan: la primera versión pasaba solo porque la base ya tenía cientos y falló en una base recién reiniciada.
- **Resultados.** Sin RLS: 5.455 correctas; RLS: 1.999; `admin` y `rules` solas, 501; desde una base recién reiniciada, `admin` entera pasa. `ruff check`, `ruff format --check`, `export_openapi.py --check`, `gen:api --check`, `export_schemas.py --check`, `typecheck`, `lint` y 453 pruebas unitarias del frontend, en verde. No hay SQL nuevo (las pruebas de RLS no cambian).
- **Mutaciones** (83, sobre el Python nuevo; archivos restaurados tras cada una): **80 detectadas y 3 equivalentes analizadas.** Dos pedían una prueba y la tienen: los formatos de fecha ISO alternativos (`20261018`, `2026-W43-1`) y un evento de otra categoría cuyo dueño es el propio administrador. Las tres equivalentes: el tope de 200 caracteres del cursor (la ruta ya limita la longitud a 200 y un cursor válido en forma mide unos 110 caracteres), y las comprobaciones de estado de `create_kb_version` y `discard_kb_document` (la función SQL rechaza lo mismo con el mismo `409`).
- **Límites conocidos.** La lista de documentos devuelve 200 filas (D-15). `kb_sync` mantiene la dependencia externa de cuadre-agents (`PUT /v1/knowledge`); el servidor de agentes de E2E sigue respondiendo 501 y se amplía en el hito 7.

### B.4 Hito 5 · Frontend de cuentas · 2026-12-09

- **Pantalla `/admin/cuentas`** (Server Component, solo lectura de metadatos): filtros por correo, rol y estado en un formulario `GET` que funciona sin JavaScript; tarjetas en móvil y tabla en escritorio (D-18); «Ver más antiguas» y «Volver a las más recientes» por cursor en la dirección (D-17); «Cambios recientes» con su propio cursor (`?actividad=`) y aviso fijo «No ves datos financieros de nadie». Lecturas en `lib/admin-api.ts` (con el token de la sesión; un cursor que la API rechaza con 422 devuelve a la primera página) y escrituras en `lib/admin-actions.ts` (Server Actions que validan la forma, reenvían a la API y no llevan ninguna regla de acceso). Toda la lógica que no es de pantalla está en `lib/admin.ts` (pura): lectura de los filtros de la dirección, `accountsHref`, `otherRoles`, `statusToggle`, `roleChangeNote` y `describeAccountActivity`. Sin ninguna regla fiscal ni de acceso en TypeScript.
- **Confirmación en la fila** (`AccountActions`, D-16 y AC-11): «Cambiar rol» abre un selector «Nuevo rol» sin valor por defecto, con los dos roles distintos del actual, el foco en el selector y «Confirmar cambio» desactivado hasta elegir (en rojo si el destino es administrador); «Suspender» y «Reactivar» abren la confirmación con el foco en «Confirmar». «Cancelar» y `Escape` cierran y devuelven el foco al botón de origen, también tras un éxito. La fila propia no ofrece acciones. No se usan diálogos del navegador.
- **Menú y portada** (D-19): «Cuentas» activa y «Base de conocimiento» como «Próximamente» hasta el hito 6, en `lib/roles.ts` (`/admin/**` ya era del administrador por colgar de su portada); la portada `/admin` gana el enlace «Gestiona las cuentas». `e2e/helpers/env.ts` y `responsive.spec.ts` ajustados.
- **Decisiones de implementación que la spec dejaba abiertas:**
  - **`Escape` no cierra la confirmación mientras hay una petición en curso**, igual que «Cancelar», que está desactivado: una confirmación no puede desaparecer a mitad de un cambio.
  - **El correo del actor se muestra tal cual** en «Cambios recientes» (`adan@example.test cambió el rol de…`). La primera versión ponía en mayúscula la inicial de todas las frases y escribía «Adan@…», que altera la dirección que lee el administrador; lo encontró la comprobación en el navegador y ya no hay `capital`. «Un administrador» (sin actor) ya empieza en mayúscula.
  - **Un cursor de actividad numérico pero enorme no es un error**: la API lo trata como «desde lo más reciente» y la pantalla enseña esa página. Solo un cursor con otra forma se ignora, y uno de cuentas que la API rechaza (422) devuelve a la primera página.
  - D-18 (las dos vistas en el DOM, una con `display:none`): el componente de la fila sale dos veces con ids propios (`useId`), y si se cambia el ancho a media confirmación esa confirmación se pierde. Límite asumido en la decisión.
- **Pruebas:** 483 unitarias del frontend en verde (453 antes del hito: 29 nuevas en `admin.test.ts` y una más en `roles.test.ts`; `route-guard.test.ts` y otra de `roles.test.ts` ganan aserciones). Las dos pruebas del tope y del recorte de la búsqueda salieron de las mutaciones. **No hay prueba automática del foco ni de `Escape`** del componente `AccountActions` (las unitarias solo alcanzan la lógica pura): se comprobaron en el navegador (abajo) y las cubrirá `admin.spec.ts` en el hito 7.
- **Mutaciones** (46 sobre `lib/admin.ts` y `lib/roles.ts`; archivos restaurados tras cada una): **44 detectadas y 2 equivalentes analizadas.** Dos sobrevivían al principio y se cubrieron con una prueba nueva (el tope de 100 caracteres de la búsqueda y que los espacios del principio no gasten caracteres). Las equivalentes: `isAccountStatus` sin la comprobación `typeof value === "string"` (el `includes` sobre la lista cerrada ya descarta lo que no es texto) y la lista cerrada de `statusOf` sobre `metadata` (su resultado solo se compara con `suspended` y `active`: cualquier otro valor cae igualmente en la frase genérica).
- **Comprobación en el navegador** (guion desechable fuera del repositorio, con la API, el servidor de agentes de E2E y la web de producción en local, solo `localhost` y datos del seed): Chromium, Firefox y WebKit a 390 y 1.440 px sobre `/admin/cuentas`: sin scroll horizontal (también con la confirmación abierta), sin errores de consola, todos los campos con etiqueta, ningún importe en pantalla, tarjetas en móvil y tabla en escritorio, paginación y «Volver a las más recientes», cursor manipulado que vuelve a la primera página, filtros por correo y rol, foco y `Escape` de las dos confirmaciones, fila propia sin acciones, y el autónomo, el gestor y la petición sin sesión llegan a `/403` y a `/login?next=…`. En Chromium a 1.440 px, además, un cambio real de rol (autónomo → gestor → autónomo) y de estado (suspender y reactivar) sobre `alicia@example.test`, con el aviso de éxito, el foco de vuelta al botón y «Cambios recientes» recogiendo los dos cambios; las cuentas del seed quedaron como estaban. Dos lecturas de la dirección que el guion hizo demasiado pronto (la redirección a `/403` y la del cursor manipulado llegan por streaming) se repitieron esperando la URL, como hace `roles.spec.ts`.
- **Resultados.** `lint`, `typecheck`, `test:unit`, `build`, `check:bundle` y `gen:api --check` en verde; `pytest backend/tests/rls -m rls -q`: 1.999 correctas (el hito no toca la base). E2E de `roles.spec.ts` y `responsive.spec.ts` en Chromium (preparación y los dos anchos, 1 worker, `E2E_WEB_PORT=3100`): 121 correctas. **No se han ejecutado en Firefox ni WebKit** (solo la comprobación del navegador de arriba) y **no se ha corrido la pasada de backend sin RLS**, que este hito no toca. El CI de GitHub no se ha ejecutado sobre este hito.
- **Límites conocidos.** `admin.spec.ts` y la pasada de los tres motores llegan en el hito 7. «Base de conocimiento» sigue desactivada en el menú y en la portada hasta el hito 6.

### B.5 Hito 6 · Frontend de la base de conocimiento · 2026-12-09

- **Pantallas** (Server Components; los componentes de cliente son solo los formularios y las confirmaciones): `/admin/conocimiento` con aviso fijo «No pegues datos personales ni de clientes», el indicador de sincronización, las pestañas por estado (enlaces con `aria-current`), la lista (tarjetas en móvil y tabla en escritorio, `min-[1280px]`) y «Nuevo documento»; `/admin/conocimiento/nuevo`; y `/admin/conocimiento/[id]`, con su `not-found` (un id que no es UUID ni se pregunta a la API). Un borrador se edita con el formulario (tipo, vigencia, título, organismo, enlace y texto; errores de todos los campos a la vez, en el resumen y junto a cada campo); un publicado o retirado se enseña en texto plano y solo lectura, con «Nueva versión» y, si está publicado, «Retirar». Si la lista llega a 200 filas, avisa de que son las 200 más recientes (D-15).
- **Lógica y acceso a la API.** `lib/kb.ts` (puro): lectura de `?estado=` y `?aviso=` con listas cerradas, valores del formulario ↔ cuerpo (vacío = `null`), errores por campo, qué acciones ofrece cada estado, texto del estado de sincronización con el motivo de la lista cerrada, y `safeSourceUrl`. `lib/kb-api.ts` (lecturas con el token de la sesión: 404 → `notFound`, 401 y 403 como en cuentas) y `lib/kb-actions.ts` (Server Actions: `submitKbDraft`, `discardKbDraft`, `retireKbDocument`, `createKbVersion`, `syncKnowledge`, sin ninguna regla de la base de conocimiento). `lib/problems.ts` gana `invalid_kb_document` con su lista cerrada de campos (`KB_FIELDS`). Componentes en `components/admin/kb/` (`kb-form`, `kb-actions`, `kb-list`, `kb-tabs`, `kb-notice`, `sync-status`).
- **Menú y portada** (D-19, ya completa): «Base de conocimiento» es un enlace en el menú del administrador y la portada `/admin` deja de anunciar «Próximamente» (enlaces a cuentas y a la base de conocimiento). `roles.test.ts`, `e2e/helpers/env.ts`, `roles.spec.ts` (el administrador ya no tiene el encabezado «Próximamente») y `responsive.spec.ts` (`/admin/conocimiento` y `/admin/conocimiento/nuevo`) ajustados.
- **Decisiones de implementación que la spec dejaba abiertas:**
  - **Sin contadores por pestaña** y «Publicados» por defecto (D-20): los contadores costarían tres llamadas y la spec no los pedía.
  - **Los saltos de línea del texto se envían como LF** (D-23): un formulario envía CRLF y el servidor no admite el retorno de carro, así que sin la normalización todo texto de varias líneas habría sido inválido sin que la persona viera por qué. Lo cubren pruebas unitarias y el guion del navegador (el texto de varias líneas con tabulador vuelve idéntico).
  - **Un nuevo documento solo se crea** (D-21): «Guardar y publicar» está en el borrador ya guardado. Si el guardado sale bien y la publicación falla, el mensaje lo dice y el borrador queda guardado.
  - **El resultado de publicar y retirar va por la dirección** (D-22): el formulario que las lanzó ya no está en pantalla tras la redirección. El texto de los siete avisos es de una lista cerrada; `?aviso=` con cualquier otra cosa (incluidos `constructor` y `__proto__`) no enseña nada.
  - **«Reintentar» devuelve el foco al estado** si sale bien: el botón desaparece al quedar sincronizado y sin esto el foco se perdería.
  - Descartar, retirar y publicar piden confirmación en la misma página y `Escape` no cierra nada con una petición en curso (publicar y retirar esperan al asistente dentro de la petición, hasta el presupuesto del cliente de agentes).
- **Pruebas:** 511 unitarias del frontend en verde (483 antes del hito: `kb.test.ts` con 27, más una en `problems.test.ts` y las ajustadas de `roles.test.ts`). **No hay prueba automática de los componentes** (foco, `Escape`, confirmaciones): la lógica que no es de pantalla está toda en `kb.ts` y lo demás se comprobó en el navegador (abajo); lo cubrirá `admin.spec.ts` en el hito 7.
- **Mutaciones** (59 sobre `lib/kb.ts`, la parte de KB de `lib/problems.ts` y `lib/roles.ts`; archivos restaurados tras cada una): **56 detectadas y 3 equivalentes analizadas.** Dos pedían una prueba y la tienen: el texto exacto de los avisos «creado» y «descartado», y un espacio dentro de la ruta de una URL (`https://www.boe.es/ruta con espacio` no es un enlace). Las tres equivalentes: `isKbStatus` sin la comprobación `typeof value === "string"` (el `includes` sobre la lista cerrada ya descarta lo que no es texto), `safeSourceUrl` aceptando `http` en la expresión regular (la segunda barrera, `new URL(...).protocol === "https:"`, lo rechaza igual) y la guarda de `last_error_code === null` en `describeSync` (`Map.get(null)` ya devuelve `undefined`).
- **Comprobación en el navegador** (guion desechable fuera del repositorio, con la API, el servidor de agentes de E2E y la web de producción en local, solo `localhost` y datos del seed):
  - **Chromium, Firefox y WebKit** a 390 y 1.440 px, sin ciclo de publicación: 98 comprobaciones en cada motor, sin errores de consola ni diálogos del navegador, sin scroll horizontal (también con errores y con la confirmación abierta), todos los campos con etiqueta; lista, pestañas y avisos; el formulario vacío da los cinco errores a la vez en el resumen (con el foco) y junto a cada campo; `http://` y una vigencia futura señalan su campo; lo escrito se conserva tras los errores; crear un borrador y guardarlo; confirmación de publicar con el foco en «Confirmar», `Escape` y «Cancelar» devolviendo el foco, y «Guardar y publicar» con errores sin publicar nada; confirmación de descartar y descartar; el autónomo, el gestor y la petición sin sesión llegan a `/403` y a `/login?next=…`; un id inexistente o malformado da «No encontramos ese documento».
  - **Ciclo completo en Chromium a 1.440 px** (crear, publicar, nueva versión, publicar la v2, que retira la v1, retirar, nueva versión y descartar, y una segunda «Nueva versión» con un borrador abierto, que el servidor rechaza con su texto), una vez con el **agente simulado** (`FakeAgentsClient`: «Sincronizado», aviso `publicado` y `retirado`) y otra con el **servidor de agentes de E2E, que responde 501** (publicar y retirar mantienen el cambio, el aviso es `publicado-pendiente` o `retirado-pendiente`, el indicador dice «Pendiente de sincronizar: el asistente no ha respondido» y «Reintentar» sigue pendiente y lo dice). En los dos: el texto publicado es exactamente el guardado, el `<b>` y el `<script>` escritos en él no se interpretan ni se ejecutan, y el enlace de la fuente abre aparte con `rel="noopener noreferrer"`. «Reintentar» con el agente simulado deja «Sincronizado» y el foco en el estado.
  - **La comprobación no encontró defectos de la pantalla.** Los fallos que salieron eran del guion: esperas (React deja un instante la página anterior oculta tras una redirección, así que hay dos textareas en el DOM y solo una visible; el formulario se repone cuando acaba la acción; WebKit aplica el foco del resumen unos milisegundos más tarde; React deja tablas `hidden` vacías como marcadores de streaming, de modo que la tabla de la lista se mira con la página estable).
- **La base de pruebas no está vacía de KB.** Las pruebas del hito 4 no se limpian entre tests y la base local tenía unos 1.450 documentos (más de 400 borradores y más de 1.000 retirados), así que la lista enseña siempre las 200 más recientes. La comprobación creó sus propios documentos y los dejó así: los borradores se descartaron, lo publicado se retiró y la sincronización quedó al día; **los retirados no se pueden borrar** (son inmutables por diseño) y quedan unos pocos de más.
- **Resultados.** `lint`, `typecheck`, `test:unit`, `build`, `check:bundle` y `gen:api --check` en verde (el hito no cambia la API ni el cliente generado). `pytest backend/tests/rls -m rls -q`: **1.998 correctas y 1 fallo intermitente ajeno al hito**, `test_invoices.py::test_the_rectifying_checks_by_name` (SPEC-W-007): la prueba elige al azar el código de la serie rectificativa entre 9.000 valores (`R-1000` a `R-9999`) y crea una docena por ejecución, así que a veces dos coinciden y salta `invoice_series_owner_code_key` (en torno al 1 % de las veces); sola pasa 3 de 3. No se ha repetido la pasada completa ni se ha corregido la prueba (fuera del alcance de esta spec). E2E de `roles.spec.ts` y `responsive.spec.ts` en Chromium (preparación y los dos anchos, 1 worker, `E2E_WEB_PORT=3100`): 125 correctas. **No se han ejecutado en Firefox ni WebKit** (solo la comprobación del navegador de arriba) ni la pasada de backend sin RLS, que este hito no toca. El CI de GitHub no se ha ejecutado sobre este hito.
- **Límites conocidos.** `admin.spec.ts`, las pruebas automáticas del foco y de `Escape` de los componentes y la ampliación de `backend/tests/agents/e2e_server.py` para que atienda `PUT /v1/knowledge` (hoy responde 501) llegan en el hito 7: hasta entonces el camino «Sincronizado» solo se ha visto con el agente simulado.

### B.6 Hito 7 · E2E, mutaciones y cierre · 2026-12-09

- **Servidor de agentes de E2E** (`backend/tests/agents/e2e_server.py`): `PUT /v1/knowledge` como el agente real y como `FakeAgentsClient` (D-25): misma barrera de clave y cabeceras que el resto, sin `X-User-Token`, cuerpo validado con `KnowledgeSnapshot` y sin `id` repetidos (los campos que el contrato no conoce se ignoran), reemplazo total, repetir la misma revisión no cambia nada, una menor da `409` sin aplicarse y los marcadores `[[kb:…]]`. No escribe el texto, los títulos ni las URLs. **17 pruebas nuevas** en `test_e2e_server.py` (99 casos en el archivo), con la misma batería contra el simulado y contra el servidor para fijar la paridad (AC-24).
- **`frontend/e2e/admin.spec.ts`** (12 pruebas por proyecto, con `helpers/admin.ts` y `helpers/kb-lock.ts`): cuentas (AC-11: el foco, `Escape`, «Cancelar», «Confirmar» desactivado hasta elegir, sin diálogos del navegador; AC-05 y AC-07 de punta a punta con una cuenta nueva, que pasa a gestora y entra en `/cartera`, se suspende y ve el aviso al volver, y se reactiva y vuelve a entrar; «Cambios recientes» recoge los tres cambios); documentos sin publicar en los seis proyectos (la lista, los errores de todos los campos a la vez, crear, guardar, confirmar, descartar); publicar con el agente que acepta (texto plano exacto, el `<b>` y el `<script>` sin ejecutarse, enlace con `rel="noopener noreferrer"`, nueva versión que retira la anterior, retirar con confirmación); el agente que falla con cada marcador y se recupera con «Reintentar» (con el foco en el estado), y retirar con el agente caído; y los permisos (AC-04, AC-25). `AdminApi` solo prepara y limpia; lo que se comprueba se hace por la pantalla. Las cinco pruebas que publican se omiten a 390 px (D-26).
- **Mutaciones.**
  - **Servidor de agentes de E2E:** 25, **24 detectadas y 1 equivalente**: un `invalid_ack` con otra revisión en vez de otro número de documentos, que también es una respuesta no válida. Una pedía una prueba y la tiene: con dos marcadores distintos manda el primero de la instantánea.
  - **Componentes contra `admin.spec.ts`** (Chromium a 1.440 px, recompilando la web con cada una): **13 de 19 hechas y las 13 detectadas** (cuentas: el foco al selector, el foco en «Confirmar», `Escape`, «Confirmar» desactivado hasta elegir, el foco de vuelta, el valor por defecto del selector; formulario de KB: el foco en «Confirmar», `Escape`, organismo y enlace según el tipo, «Guardar y publicar» solo en un borrador guardado, el foco de vuelta; acciones: el foco en «Confirmar» y `Escape`). **Quedan 6 sin ejecutar** porque el sistema paró el lote por falta de memoria y se decidió no repetirlas aquí: el foco al estado tras «Reintentar», que «Reintentar» desaparezca al sincronizar, `rel` y `target` del enlace de la fuente, el texto publicado como HTML y que lo publicado se pueda editar. Las cubren aserciones de `admin.spec.ts` (están escritas) pero no se ha comprobado que muerdan.
- **Resultados desde una base recién reiniciada** (`npx supabase db reset`, autorizado por la persona; se pierden los datos sintéticos que dejaban las pruebas): contratos (`export_schemas --check` y `validate_examples`), **RLS 1.999 correctas** (la prueba intermitente de W-007 no se repitió), `admin` y `agents` 1.063, **backend sin RLS 5.476**, `ruff check` y `ruff format --check`, `export_openapi --check`, `gen:api --check`, `lint`, `typecheck`, **511 unitarias**, `build` y `check:bundle`, todos con código 0. **E2E de `admin.spec.ts`, `roles.spec.ts` y `responsive.spec.ts`**, con 1 worker y `E2E_WEB_PORT=3100`: **Chromium 144 correctas y 5 omitidas, WebKit 144 correctas y 5 omitidas, Firefox 143 correctas, 5 omitidas y 1 fallo intermitente**.
- **Fallo intermitente de Firefox.** `AC-05, AC-07` en `firefox-390`: todas las comprobaciones pasaron y falló el cierre porque el vigilante de errores vio un `console.error` sin mensaje desde un chunk de Next (el que se registra al cortar una navegación cuando la sesión se cierra por la suspensión). Repetido 4 veces en cada ancho de Firefox pasó 8 de 8 sin ningún error. No se ha explicado la causa ni se ha tocado el vigilante.
- **Lo que no se ha hecho.** El CI de GitHub se ejecutó en el PR #3 (run 48315264632 sobre 099bab9) y salió en verde con los cinco trabajos, entre ellos RLS (NFR-06) y el E2E de Playwright en los tres motores; la spec pasa a `hecha`. Las 6 mutaciones de componentes pendientes. La prueba intermitente de RLS de W-007 (`test_the_rectifying_checks_by_name`) no se ha corregido (fuera del alcance de esta spec). Cuadre-agents sigue sin implementar `PUT /v1/knowledge`: hasta entonces la web solo se ha probado con el agente simulado y con el servidor de E2E.
- **Hallazgos para otras specs.** Los E2E pesan mucho en memoria: un lote de mutaciones fue parado por el sistema. Next conserva oculta en el DOM la pantalla anterior tras una navegación del cliente, y los localizadores por etiqueta o por rol que no filtran lo visible encuentran dos elementos: las pruebas de este hito navegan con carga completa o filtran lo visible.
