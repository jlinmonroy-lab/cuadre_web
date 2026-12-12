---
tipo: spec
id: SPEC-W-021
titulo: El asistente en una ventana flotante, minimizable y presente en todos los apartados
estado: hecha
prioridad: should
riesgo: medio
historias: [US-002]
requisitos: [RF-016, RF-017, RF-018]
nfr: [NFR-07, NFR-08]
restricciones: [RES-05]
adr: [0012, 0013, 0016]
depende_de: [SPEC-W-004]
bloquea: []
fecha: 2026-12-11
---

# SPEC-W-021 · El asistente en una ventana flotante

> El chat deja de ser un apartado propio (`/asistente`, SPEC-W-004 D-14) y pasa a una **ventana flotante en la esquina inferior
> derecha**, presente en **todos los apartados** del rol `usuario`, que se puede **minimizar** a un botón. El historial de
> conversaciones (abrir, empezar una nueva, borrar) va dentro de la ventana. Solo cambia el frontend: la API, la base de datos y el
> contrato C2 siguen igual.

## 1. Contexto

- **Situación de partida** (SPEC-W-004, hecha):
  - `/asistente` es una página con la lista de conversaciones y el hilo, y hay una entrada «Asistente» en el menú del `usuario`.
  - El envío va por el Route Handler `POST /asistente/enviar`, que reenvía el SSE de la API; el navegador no ve el JWT.
  - La lista y el detalle los lee el Server Component con `lib/chat-api.ts`, y el borrado es la acción de servidor `deleteConversation`.
  - Al terminar la primera respuesta, `Assistant` navega a `/asistente?c=<id>`; las demás veces llama a `router.refresh()`.
  - Al salir de la pantalla, la lectura se corta y la respuesta queda interrumpida.
- **Petición de la persona** (2026-12-11, al probar los agentes en local): quiere el asistente en la esquina inferior derecha, en todas las pestañas y minimizable, en lugar de en una pestaña propia.
- **Lo que ya decidió:**
  - el historial va **dentro** de la ventana, y se quitan la página y la entrada del menú;
  - la ventana empieza **minimizada**;
  - en el móvil se abre a **pantalla completa**.

## 2. Objetivo

Que el `usuario` pueda preguntar al asistente desde cualquier apartado sin perder lo que está haciendo, y que la conversación siga
viva mientras navega.

## 3. Alcance explícito

- **Componentes nuevos:**
  - `AssistantDock`, con el botón, el panel, el estado y la carga de la lista y de la conversación;
  - `ConversationMenu`, que abre conversaciones con botones en lugar de enlaces.
- **Cambios en componentes existentes:**
  - `Assistant` deja de navegar;
  - `DeleteConversation` avisa con un `onDeleted` en lugar de usar `router`.
- **Lecturas y redirección:**
  - dos Route Handlers de lectura, `GET /asistente/conversaciones` y `GET /asistente/conversaciones/[id]`;
  - la redirección de `/asistente`.
- **Menú y portada:** fuera la entrada «Asistente» del menú, y el enlace de `/inicio` pasa a botón.
- **Pruebas:** unitarias de los Route Handlers y del estado, y E2E adaptadas y nuevas.

## 4. Alcance excluido

- **Chat del gestor o del administrador:** siguen sin asistente (W-004 D-01).
- **Arrastrar o cambiar el tamaño de la ventana**, y las notificaciones.
- **Cambios en la API, la base de datos o el contrato C2.**

## 5. Contrato de interfaces

### 5.1 Route Handlers nuevos (mismo origen, sesión por cookies)

| Ruta | Respuesta |
|---|---|
| `GET /asistente/conversaciones` | `200 {items: ConversationSummary[]}` |
| `GET /asistente/conversaciones/{id}` | `200 ConversationDetail` · `404 {code: "not_found", message}`; también si `id` no es un uuid |

- **Origen y sesión:** comprueban el mismo origen (`Sec-Fetch-Site` y `Origin`, igual que `/asistente/enviar`) y leen la sesión
  con `sessionToken()`.
- **Fallos:**
  - sin sesión, `401 {code: "session", message}`;
  - otro origen, `403 {code: "forbidden", message}`;
  - son los mismos códigos que `/asistente/enviar` (`lib/chat-handler.ts`), para que el cliente los trate igual;
  - API caída o cualquier otro error, `503 {code: "unavailable", message}`.
- **Textos:** los mensajes son fijos y en español. Nunca se reenvía el cuerpo de un error de la API.
- **Caché:** `Cache-Control: no-store`.

### 5.2 Estado en el navegador

- **Clave:** `sessionStorage["cuadre.asistente"] = {"open": boolean, "conversationId": uuid | null}`.
- **Si el valor no vale:** si no es válido (JSON roto, tipos erróneos o un id que no es un uuid), se ignora y se empieza
  minimizada, sin conversación.

## 6. Restricciones y decisiones (confirmadas el 2026-12-11)

| D | Decisión propuesta |
|---|---|
| D-01 | **Dónde va:** `AssistantDock` es un componente de cliente que monta `AppShell` solo si `me.role === "usuario"`. El layout de `(app)` no se vuelve a montar al navegar, así que la conversación en curso, y su flujo si está llegando, sobreviven al cambiar de apartado |
| D-02 | **Estado (§5.2):** empieza minimizada. Recuerda si está abierta y qué conversación muestra durante la sesión de esa pestaña. Al recargar, si había conversación, la vuelve a cargar; si ya no existe (404), empieza una nueva sin error |
| D-03 | **Lecturas con Route Handlers del mismo origen (§5.1),** como `/asistente/enviar`: el navegador nunca ve el JWT (W-004 D-02). El borrado sigue con la acción de servidor `deleteConversation` |
| D-04 | **`Assistant` sin navegación:**<br>• recibe `onConversation(id)` y `onSettled()` en lugar de usar `router.replace` y `router.refresh`;<br>• el dock guarda el id y vuelve a leer la lista al terminar cada respuesta;<br>• flujo, «Detener», valoración, aviso, contador y «Reintentar» no cambian |
| D-05 | **Ventana:**<br>• **minimizada:** un botón «Asistente», fijo abajo a la derecha, con `aria-expanded` y `aria-controls`;<br>• **abierta:** un panel no modal (`role="dialog"`, `aria-label="Asistente"`). Su cabecera tiene el título, «Nueva conversación», «Conversaciones (n)» (un desplegable con la lista, cada una se abre con un botón y la abierta se puede borrar) y «Minimizar»;<br>• **Escape** minimiza. Al abrir, el foco va al campo de escribir; al minimizar, vuelve al botón;<br>• **tamaño:** por debajo de 640 px ocupa la pantalla completa; desde 640 px mide unos 400 px de ancho y `min(640px, 100dvh − 2rem)` de alto, con su propio desplazamiento interior;<br>• `main` gana un margen inferior para que el botón no tape lo último de la página;<br>• sin scroll horizontal a 390 ni a 1.440 px (W-016) |
| D-06 | **Respuesta en curso:**<br>• minimizar o cambiar de apartado **no** la corta, y el botón dice «Asistente · escribiendo…»;<br>• recargar o cerrar la pestaña sí la corta, como hasta ahora: la API guarda lo recibido como interrumpido;<br>• sustituye la parte de D-14 de W-004 según la cual salir de la pantalla cortaba la lectura |
| D-07 | **Direcciones antiguas:**<br>• `/asistente` (también con `?c=`) redirige a `/inicio?asistente=abierto`. El dock se abre al ver ese parámetro y lo quita de la dirección con `history.replaceState`, sin otra navegación;<br>• gestor y administrador siguen yendo a `/403`;<br>• el enlace «Pregunta al asistente» de `/inicio` pasa a ser un botón que abre el dock |
| D-08 | **Solo frontend:** sin cambios en la API, la base de datos, la RLS ni el contrato |

## 7. Criterios de aceptación (Given-When-Then)

- **AC-01** *Given* un `usuario` en cualquier apartado, *Then* ve el botón «Asistente» abajo a la derecha y no hay entrada «Asistente» en el menú. *Given* un `gestor` o un `admin`, *Then* no hay botón.
- **AC-02** *Given* la primera visita de la sesión, *Then* la ventana está minimizada. *When* pulsa el botón, *Then* se abre con el foco en el campo. *When* pulsa «Minimizar» o Escape, *Then* se cierra y el foco vuelve al botón.
- **AC-03** *Given* una pregunta enviada, *Then* la respuesta llega token a token con sus fuentes y se puede valorar, como en W-004.
- **AC-04** *Given* una respuesta llegando, *When* minimiza o navega de `/gastos` a `/facturas`, *Then* la respuesta no se corta: al volver a abrir está completa y guardada.
- **AC-05** *Given* la ventana abierta con una conversación, *When* recarga la página, *Then* sigue abierta con esa conversación.
- **AC-06** *Given* varias conversaciones, *When* abre «Conversaciones», *Then* las ve y puede abrir cualquiera. «Nueva conversación» deja el hilo vacío.
- **AC-07** *Given* la conversación abierta, *When* la borra y confirma, *Then* desaparece de la lista y la ventana queda en una conversación nueva.
- **AC-08** *Given* `/asistente` o `/asistente?c=<id>`, *Then* un `usuario` va a `/inicio` con la ventana abierta, y un `gestor` o un `admin` van a `/403`.
- **AC-09** *Given* las lecturas nuevas, *Then* cumplen §5.1: otro origen da 403, sin sesión da 401, una conversación ajena o inexistente da 404, y ningún error lleva el cuerpo de la API.
- **AC-10** *Given* 390 px, *When* se abre, *Then* ocupa la pantalla sin scroll horizontal. *Given* 1.440 px, *Then* es una ventana en la esquina y la página de detrás sigue usable.
- **AC-11** *Given* lo que llega al navegador (HTML, scripts, flujo y peticiones), *Then* no lleva la sesión ni la clave de agentes (como W-004).
- **AC-12** *Given* las pruebas E2E de W-004 adaptadas a la ventana, *Then* siguen pasando todas.

## 8. Criterios de verificación ejecutables

```powershell
npm --prefix frontend run lint ; npm --prefix frontend run typecheck ; npm --prefix frontend run test:unit
npm --prefix frontend run build ; npm --prefix frontend run check:bundle
npm --prefix frontend exec -- playwright test e2e/chat.spec.ts e2e/roles.spec.ts e2e/responsive.spec.ts --workers=1
pytest backend/tests/rls -m rls -q   # no cambia nada del esquema; definición de hecho
```

## Anexo A · Hitos

1. Route Handlers de lectura con pruebas unitarias (AC-09).
2. `Assistant` sin navegación, `AssistantDock`, `ConversationMenu`, `AppShell`, menú, portada y redirección (AC-01, AC-02 y AC-04 a AC-08, AC-10).
3. E2E adaptadas y nuevas (AC-03, AC-11 y AC-12). Nota en el Anexo de W-004 y `tasks.json`.

## Anexo B · Registro

### B.0 Decisiones · 2026-12-11

- **Elegidas por la persona:** el historial va dentro de la ventana, la ventana empieza minimizada y en el móvil ocupa la pantalla completa.
- **D-01 a D-08:** confirmadas sin cambios.
- **Códigos de error de §5.1:** se alinearon con los de `/asistente/enviar` (`session` y `forbidden`).

### B.1 Hitos 1 y 2 · lecturas y ventana · 2026-12-11

- **Lecturas** (`lib/chat-read-handler.ts`, con dependencias inyectadas como `chat-handler.ts`):
  - Route Handlers `app/(app)/asistente/conversaciones/route.ts` y `.../[id]/route.ts`;
  - un id que no es un uuid da 404 sin preguntar a la API;
  - un 404 de la API en la **lista** es un fallo del servicio, no «no encontrada».
  - 7 pruebas unitarias.
- **Ventana:**
  - **`AssistantDock`:** se carga solo en el navegador (`AssistantDockLoader`, `next/dynamic` con `ssr: false`), porque su estado sale de `sessionStorage` y de la dirección. Así no hay desajuste de hidratación ni efectos que llamen a `setState`, que la regla `react-hooks/set-state-in-effect` rechaza;
  - **el hilo (`Assistant`):** se queda montado aunque la ventana esté minimizada o muestre la lista, solo oculto, para que la respuesta no se corte (D-06);
  - **`Assistant`:** sin `router` (D-04), con `onConversation`, `onSettled` y `onBusyChange`;
  - **`DeleteConversation`:** con `onDeleted`;
  - **`ConversationMenu`:** botones en lugar de enlaces;
  - **`OpenAssistantButton` en `/inicio`:** abre la ventana con un evento de ventana, sin navegar;
  - **`lib/assistant-dock-state.ts`:** el estado de §5.2 y el parámetro `?asistente=abierto`, con 4 pruebas unitarias.
- **Lo que se retira:**
  - `components/assistant/conversation-list.tsx` y `lib/chat-api.ts`, que quedaban sin uso;
  - «Asistente» del menú. `/asistente` sigue siendo una sección del `usuario` para poder redirigir.
- **Pruebas unitarias adaptadas:** `roles.test.ts` (el menú) y `chat-safety.test.ts` (la lista de archivos que se vigilan).
- **Resultado:** lint y typecheck en verde; 528 pruebas unitarias; `build` y `check:bundle` en verde.

### B.2 Hito 3 · E2E · 2026-12-11

- **`e2e/helpers/chat.ts`:**
  - `openAssistant` abre la ventana desde un apartado;
  - `conversationId` lee `sessionStorage`;
  - `openList` y `conversationLink` trabajan sobre el desplegable de la ventana.
- **`chat.spec.ts`:**
  - «salir de la pantalla la interrumpe» pasa a ser «minimizar o cambiar de apartado no corta la respuesta, que se guarda completa» (D-06): Escape con la respuesta llegando, el botón dice «Asistente · escribiendo…» y recibe el foco, se va a Facturas por el menú, se vuelve a abrir, la respuesta termina y al recargar está completa. Es el mismo envío, sin gastar más del presupuesto de 20 por hora. El corte al recargar no se prueba aquí: el agente de E2E termina antes de que la recarga llegue, así que la prueba no sería estable;
  - borrar y «cuenta ajena» comprueban el 404 de `GET /asistente/conversaciones/{id}` desde la página, y la vuelta a una conversación nueva al recargar;
  - caso nuevo: empieza minimizada, el foco, Escape, el botón «Minimizar» y que se recuerda al navegar y al recargar.
- **`roles.spec.ts`:**
  - el botón aparece en varios apartados del autónomo, abajo a la derecha, y ya no hay entrada en el menú;
  - `/asistente` y `/asistente?c=` llevan a `/inicio` con la ventana abierta;
  - «Pregunta al asistente» abre la ventana;
  - gestor y administrador no tienen botón.
- **`responsive.spec.ts`:** `/asistente` sale de la lista de pantallas. Caso nuevo: a 390 px la ventana ocupa la pantalla completa, y a 1.440 px mide 400 px a 1 rem de los bordes.
- **Fallos de la app que encontraron las E2E, y su arreglo:**
  - **«Pregunta al asistente» no siempre abría la ventana (Firefox).** El evento de ventana de B.1 se perdía si se pulsaba mientras la ventana aún se cargaba. Ahora es un enlace a `/inicio?asistente=abierto` (funciona sin JavaScript) que, con JavaScript, avisa a la ventana mediante un almacén de peticiones (`lib/assistant-open-requests.ts`, leído con `useSyncExternalStore`, 1 prueba unitaria). Una petición hecha antes de que la ventana se monte no se pierde.
  - **Escape no minimizaba tras enviar (WebKit).** Safari no da el foco a un botón al pulsarlo, así que el foco quedaba fuera del panel. Ahora Escape se escucha en todo el documento mientras la ventana está abierta.
- **Ajustes de las pruebas** (no de la app):
  - a 390 px la ventana abierta tapa el menú, así que esos casos navegan con `goto`;
  - los 404 esperados de `GET /asistente/conversaciones/{id}` se declaran como errores de consola esperados;
  - las lecturas de «cuenta ajena» van por `page.request`, con `sec-fetch-site: same-origin`;
  - el título de la conversación se lee antes de enviar.
- **Pasadas (todas con 1 worker en el puerto 3200):**
  1. seis proyectos: 467 pasan y 29 fallan; se ajustan las pruebas;
  2. solo las que fallaron: 27 pasan y 5 fallan;
  3. seis proyectos: 492 pasan y 4 fallan (los dos fallos de la app descritos arriba, en Firefox y WebKit);
  4. seis proyectos: el sistema la detuvo por falta de memoria a mitad de pasada. No cuenta como resultado;
  5. Chromium a 390 y 1.440 px, con los dos arreglos: **166 pasan, 0 fallan y 1 se omite** (la de `chat.spec.ts` que solo corre en `chromium-1440`).
- **Resultado:**
  - lint y typecheck en verde; 529 pruebas unitarias; `build` y `check:bundle` en verde;
  - E2E de Chromium en verde (pasada 5);
  - `pytest backend/tests/rls -m rls`: 2.038 pasan.
- **Pendiente para «hecha»:** volver a pasar en Firefox y WebKit los dos arreglos de la app (su última pasada completa, la 3, fue anterior a ellos) y el CI.

### Adaptación a SPEC-W-016 · 2026-12-12

- Al fusionar `main`: `/asistente` sale de `e2e/helpers/pages.ts` (redirige) y la ventana abierta pasa por axe en `responsive.spec.ts`.
- `chat-read-handler.test.ts` nombraba `psycopg` en un dato de prueba y `test_frontend_scope` lo rechaza.
- En verde: lint, typecheck, 529 unitarias, `build`, `check:bundle`, `ruff`, RLS 2.038, reglas 144, y agentes y chat.
- E2E de `chat`, `roles` y `responsive` con 1 worker: Chromium y Firefox a 390 y 1.440 px y WebKit a 390 px sin fallos. Las 88 de `webkit-1440` no llegaron a ejecutarse: el proceso de Playwright no arrancaba por falta de memoria (`3221225794`) y el sistema detuvo la pasada.
- Pendiente: `webkit-1440`, `test:a11y`, `test:lighthouse` y el CI.

### Cierre · 2026-12-12

- CI de GitHub en verde en las seis comprobaciones sobre c986173 (run 49018482611) y PR #7 fusionada en main (368d42a) por la persona el 2026-12-12.
- El CI cubre lo que no se pudo pasar en local: WebKit a 1.440 px, los flujos clave, los anchos intermedios y Lighthouse.
