---
tipo: spec
id: SPEC-W-016
titulo: Adaptable y accesible: 390/1.440 px, Lighthouse ≥ 90 y tres navegadores
estado: hecha
prioridad: must
riesgo: bajo
historias: [US-011]
requisitos: []
nfr: [NFR-10]
restricciones: []
adr: [0002, 0010]
depende_de: [SPEC-W-002, SPEC-W-003, SPEC-W-004, SPEC-W-005, SPEC-W-006, SPEC-W-007, SPEC-W-008, SPEC-W-009, SPEC-W-010, SPEC-W-011, SPEC-W-012, SPEC-W-013]
bloquea: []
fecha: 2026-12-10
---

# SPEC-W-016 · Adaptable y accesible: 390/1.440 px, Lighthouse ≥ 90 y tres navegadores

> **Auditoría transversal** de la interfaz terminada. Comprueba con pruebas automáticas que **los tres flujos clave del charter** (emitir factura, subir gasto y ver trimestre) **se completan a 390 y a 1.440 px** en Chromium, Firefox y WebKit, sin scroll horizontal, con todos los campos etiquetados y **también solo con teclado**. Añade **axe-core (WCAG 2.1 A y AA)** a todas las pantallas y **Lighthouse** a las de los flujos clave, con **accesibilidad ≥ 90** como puerta del CI, y corrige lo que no llegue. Cada spec anterior ya cuida sus propias pantallas; esta mira el conjunto y cierra NFR-10.

## 1. Contexto

**Lo que piden los documentos que mandan.**

- **NFR-10** (`docs/03-prd.md`): «Flujos clave a 390 px y 1.440 px sin scroll horizontal en Chrome, Safari y Firefox; Lighthouse ≥ 90 *(propuesto)*». Verificación: «Playwright y Lighthouse en integración continua». No dice a qué categoría de Lighthouse se refiere el 90.
- **Charter**, fila de métricas «Uso en ordenador y móvil»: «Los flujos clave (emitir factura, subir gasto, ver trimestre) se completan a 390 px y a 1.440 px de ancho sin scroll horizontal, con **accesibilidad** Lighthouse ≥ 90 *(propuesto)*». Es el único sitio que dice la categoría.
- **US-011** (must): en un móvil de 390 px, «Hacer una foto» en Gastos lleva la foto a la lectura de US-001, y ninguna pantalla necesita scroll horizontal.
- **ADR-0002**: la accesibilidad y la adaptación son un requisito de cada pantalla, no de una fase final. **ADR-0010**: Playwright en los tres motores con proyectos de 390 y 1.440 px, y «Lighthouse CI para accesibilidad ≥ 90 (propuesto)».

**Lo que ya existe.**

1. **`frontend/e2e/responsive.spec.ts`** (W-001 AC-14), en los seis proyectos (3 motores × 390×844 y 1.440×900):
   - Las páginas sin sesión (`/login`, `/registro`, `/recuperar`) no tienen scroll horizontal y tienen todos los campos etiquetados.
   - En 18 páginas con sesión (las de lista de cada apartado, `/403`, `/cartera` y `/admin/*`) comprueba que no hay scroll horizontal y que la navegación está en su sitio: barra superior por debajo de 901 px y lateral desde 901.
   - En `/login` comprueba «Saltar al contenido» y el foco visible.
2. **Ayudantes** `frontend/e2e/helpers/layout.ts`: `expectNoHorizontalScroll` (`scrollWidth <= innerWidth`) y `expectEveryFieldLabelled` (cada `input`, `select` o `textarea` visible tiene etiqueta). Cada spec, de W-002 a W-015, los usa en sus pantallas y añade lo suyo: el estado también como texto (no solo con color), `aria-live`, las casillas etiquetadas y el gráfico con una tabla equivalente.
3. **La interfaz** sigue los tokens del prototipo (`frontend/src/app/globals.css`): `:focus-visible` con contorno de 2 px, `prefers-reduced-motion` global y `--breakpoint-nav` a 901 px. El campo de foto de Gastos ya lleva `capture="environment"` (`components/documents/upload-panel.tsx`).

**Lo que falta.**

1. **Nada mide la accesibilidad de forma automática.** No hay `@axe-core/playwright` ni Lighthouse en el repositorio. `axe-core` solo está como dependencia de `eslint-plugin-jsx-a11y`, que `eslint-config-next` activa con pocas reglas y casi todas como aviso. `.lighthouseci/` está en `.gitignore`, pero no hay ninguna configuración. La verificación de `tasks.json` pedía `lhci autorun`, que no está instalado.
2. **Nadie prueba los flujos clave enteros a los dos anchos.** Las specs de cada apartado comprueban las pantallas una a una (sobre todo a 1.440 px en sus flujos largos), pero ninguna prueba recorre emitir, subir o consultar de principio a fin a 390 px en los tres motores.
3. **Nadie prueba el teclado** más allá del foco de `/login`: ningún flujo se ha completado sin ratón.
4. **Hay páginas fuera de `responsive.spec.ts`:** `/restablecer` y las de detalle (`/facturas/[id]`, `/gastos/[id]`, `/gastos/registrados/[id]`, `/cartera/[ownerId]`, `/cartera/[ownerId]/facturas/[id]` y `/admin/conocimiento/[id]`). En las páginas con sesión no se comprueban las etiquetas.
5. **Los anchos intermedios no se prueban.** W-003 dejó anotado que la lista de Gastos pasa de tarjetas a tabla a 1.280 px y que no se ha probado entre 390 y 1.440.
6. **El CI no tiene sitio para más en el trabajo E2E:** ya tarda unos 37 minutos de un límite de 40 (PR #4).

**Decisiones vigentes** (no se reabren): los tokens de diseño del prototipo (CLAUDE.md, «Interfaz»), los tres motores y los dos anchos de ADR-0010, `next start` (producción) en los E2E, los datos sintéticos (RES-07) y una cuenta de E2E por worker.

**Decisiones de la persona (2026-12-10):** confirma D-01 a D-09 tal como se proponen.

| ID | Decisión | Alternativa y coste |
|---|---|---|
| D-01 | **Umbrales de Lighthouse** *(decidida)*: **bloquean accesibilidad ≥ 90 y buenas prácticas ≥ 90**; **rendimiento se mide y se informa, pero no bloquea**; SEO no se mide (son pantallas tras sesión) | Que rendimiento también bloquee: en los runners compartidos de GitHub varía ±10 puntos entre ejecuciones y daría fallos sin cambio de código. Solo accesibilidad, como dice el charter: buenas prácticas sale casi gratis y detecta errores de consola y cabeceras |
| D-02 | **Lighthouse desde Playwright** *(decidida)*: el paquete `lighthouse` (API de Node) en una prueba nueva `frontend/e2e/lighthouse.spec.ts`, solo en Chromium, con Chromium lanzado con puerto de depuración. Reutiliza la sesión que guarda `auth.setup.ts` y los mismos tres servidores. Mide cada pantalla con el perfil **móvil (390 px)** y el de **escritorio (1.440 px)** y guarda los informes HTML y JSON como artefacto del CI | `@lhci/cli autorun`: necesita un guion de Puppeteer para iniciar sesión, un segundo montaje de servidores y otra dependencia de navegador. La verificación de `tasks.json` deja de pedir `lhci autorun` |
| D-03 | **axe-core en todas las pantallas** *(decidida)*: `@axe-core/playwright` con las etiquetas `wcag2a`, `wcag2aa`, `wcag21a` y `wcag21aa`, en todas las páginas de `responsive.spec.ts` y en cada paso de los flujos clave, en los seis proyectos. **Cero infracciones** de impacto `serious` o `critical`. Las de impacto `moderate` o `minor` también se corrigen, salvo excepción **anotada una a una** en el Anexo B (regla, página y motivo) y desactivada solo para ese selector | Solo Lighthouse: usa axe por dentro, pero solo en Chromium y con una nota agregada que esconde cuál falla. Solo `serious` y `critical`: deja pasar problemas reales sin rastro |
| D-04 | **Flujos clave de principio a fin** *(decidida)*, a 390 y a 1.440 px en los tres motores (`frontend/e2e/flujos-clave.spec.ts`). En cada paso: sin scroll horizontal, todos los campos etiquetados y axe limpio. **Emitir factura**: el formulario de `/facturas` con un cliente, la vista previa, emitir y el detalle con su PDF. **Subir gasto**: `/gastos/nuevo` con el campo de foto (`capture`, US-011) y el agente de E2E, la revisión y el registro. **Ver trimestre**: el 303 y el 130 de `/trimestres` con sus casillas y documentos | Solo pantallas sueltas, como ahora: «se completan» (charter) quedaría sin probar a 390 px |
| D-05 | **Solo teclado** *(decidida)*: los tres flujos se completan **sin ratón** (Tab, Mayús+Tab, Intro, Espacio y flechas en los selectores), en Chromium a 1.440 px, comprobando en cada control que el foco es visible (el contorno de `:focus-visible`) y que el orden sigue el visual | En los seis proyectos: WebKit en Playwright no tabula a los enlaces por defecto (se vio en W-001) y Firefox difiere en `select`; el teclado se prueba bien en un motor y el resto ya lo cubre axe |
| D-06 | **Cobertura de páginas** *(decidida)*: entran en `responsive.spec.ts` `/restablecer` y las seis páginas de detalle, con datos que siembra cada prueba; `expectEveryFieldLabelled` se aplica también a las páginas con sesión; y un **barrido de anchos** (768, 900, 901, 1.280 y 1.439 px) solo en Chromium y solo para el scroll horizontal y la navegación, en todas las páginas | Barrer los anchos en los tres motores: multiplica por seis el tiempo para un fallo que no depende del motor |
| D-07 | **Contraste y tokens** *(decidida)*: el contraste lo mide axe (`color-contrast`, AA: 4,5:1 en texto normal y 3:1 en grande). **Mandan los tokens del prototipo**, pero si un par de colores no llega a AA, se ajusta el token lo mínimo y se anota en el Anexo B con el valor antiguo, el nuevo y la proporción | Dejar el token y desactivar la regla: incumple WCAG AA, que es justo lo que mide el 90 del charter |
| D-08 | **Un trabajo de CI nuevo** *(decidida)*: «Accesibilidad y Lighthouse», con la pila local, aparte del E2E. Corre `flujos-clave.spec.ts`, `lighthouse.spec.ts` y el barrido de anchos; `responsive.spec.ts` con axe sigue en el E2E. **Se propone que sea obligatorio para hacer merge**, junto a «RLS (NFR-06)». La protección de `main` la cambia la persona en GitHub | Meterlo en el trabajo E2E: pasa del límite de 40 min. Que no sea obligatorio: el 90 se podría perder sin que nadie lo vea |
| D-09 | **Lector de pantalla manual** *(decidida)*: una lista de comprobación en el Anexo C (NVDA con Firefox y VoiceOver con Safari sobre los tres flujos) que la persona o el equipo pasa a mano una vez. Se anota el resultado, pero no es una puerta automática | Automatizarlo: no hay herramienta fiable en el CI |

**Preguntas** (resueltas al cerrar):

- **P-01:** si alguna corrección de accesibilidad pide un cambio visible de diseño (por ejemplo, subrayar los enlaces del texto), ¿se hace aquí o va a otra spec? *Propuesta:* aquí, si es lo mínimo para cumplir un criterio, y se anota en el Anexo B. *Resuelta:* así se hizo; la única corrección visible fue el contorno de foco de «Hacer una foto» y «Subir archivo» (B.3), sin otro cambio de diseño.
- **P-02:** ¿WCAG 2.1 o 2.2? *Propuesta:* 2.1 AA, que es lo que mide axe por defecto y lo que exige la norma europea EN 301 549 vigente. 2.2 añade sobre todo el tamaño de los objetivos táctiles, que se puede añadir después con `wcag22aa`. *Resuelta:* WCAG 2.1 AA (`AXE_TAGS` en `helpers/a11y.ts`); 2.2 queda como trabajo futuro, en otra spec.

## 2. Objetivo

Demostrar con pruebas automáticas en el CI que **los flujos clave se completan a 390 y a 1.440 px en los tres motores**, también solo con teclado, sin scroll horizontal y con todos los campos etiquetados; que **ninguna pantalla tiene infracciones de WCAG 2.1 AA** según axe; y que las pantallas de los flujos clave **sacan 90 o más en accesibilidad y en buenas prácticas de Lighthouse**, con móvil y escritorio. Lo que no llegue se corrige en la interfaz.

## 3. Alcance explícito

### 3.1 Pruebas (frontend)

- `frontend/e2e/helpers/a11y.ts`: `expectNoAxeViolations(page, { exclude? })` con las etiquetas de D-03, que adjunta el informe al resultado de la prueba y muestra cada infracción con su regla, su selector y su página.
- `frontend/e2e/responsive.spec.ts`: axe en cada página; `/restablecer` y las páginas de detalle (D-06); etiquetas en las páginas con sesión.
- `frontend/e2e/anchos.spec.ts`: el barrido de anchos de D-06 (Chromium).
- `frontend/e2e/flujos-clave.spec.ts`: los tres flujos a los dos anchos (D-04) y con teclado (D-05).
- `frontend/e2e/lighthouse.spec.ts` y `frontend/e2e/helpers/lighthouse.ts`: las mediciones de D-01 y D-02, con los umbrales en una constante y los informes en `test-results/lighthouse/`.
- `frontend/playwright.config.ts`: los proyectos o el filtro que hagan falta para que el trabajo nuevo de CI corra solo lo suyo, sin tocar lo que ya corre en el E2E.

### 3.2 Interfaz (frontend)

- Las correcciones que pidan axe, Lighthouse y el teclado, en los componentes de `frontend/src/components/**` y en `globals.css`, y los tokens solo como dice D-07. Cada corrección se anota en el Anexo B con la regla o el criterio que la pide.

### 3.3 CI

- `.github/workflows/ci.yml`: el trabajo «Accesibilidad y Lighthouse» (D-08), con la pila local y los tres servidores como en el E2E, Chromium, Firefox y WebKit para `flujos-clave.spec.ts` y Chromium para el resto, y los informes de Lighthouse como artefacto **siempre** (no solo si falla).
- `frontend/package.json`: las dependencias `@axe-core/playwright` y `lighthouse` (devDependencies, versiones fijadas) y los scripts `test:a11y` y `test:lighthouse`.

### 3.4 Documentación

- `docs/04-specs/tasks.json` (estado y verificación) y esta spec.

## 4. Alcance excluido

- **Rediseño** de pantallas o de la navegación: solo las correcciones mínimas para cumplir un criterio (P-01).
- **Presupuesto de tamaño o de tiempo de carga** (LCP, bundle): ningún NFR lo pide. El rendimiento de Lighthouse se informa sin bloquear (D-01).
- **SEO** e **instalación como PWA**.
- **El lector de pantalla automatizado** (D-09) y **WCAG 2.2** (P-02).
- **Las pantallas públicas** que no sean de la app (no hay landing) y **los correos** (W-014).
- **El backend:** esta spec no cambia ninguna ruta ni migración. `backend/openapi.json` y `frontend/src/api/schema.d.ts` no cambian.

## 5. Contrato de interfaces

### 5.1 Ayudantes de prueba

```ts
// frontend/e2e/helpers/a11y.ts
export async function expectNoAxeViolations(page: Page, options?: { exclude?: string[]; label?: string }): Promise<void>;

// frontend/e2e/helpers/lighthouse.ts
export type LighthouseScores = { accessibility: number; bestPractices: number; performance: number };
export async function audit(page: Page, url: string, form: "mobile" | "desktop", name: string): Promise<LighthouseScores>;
export const THRESHOLDS = { accessibility: 90, bestPractices: 90 } as const; // D-01: rendimiento se informa, no bloquea
```

### 5.2 Scripts

```text
npm --prefix frontend run test:a11y         # flujos-clave.spec.ts y anchos.spec.ts (los tres motores donde toca)
npm --prefix frontend run test:lighthouse   # lighthouse.spec.ts (Chromium), informes en frontend/test-results/lighthouse/
```

### 5.3 Pantallas que mide Lighthouse

`/login`, `/inicio`, `/facturas` (con el formulario abierto), `/facturas/[id]`, `/gastos`, `/gastos/nuevo`, `/gastos/[id]` (en revisión), `/trimestres` y `/trimestres?model=130`, cada una en móvil y en escritorio.

## 6. Restricciones técnicas

1. **Datos sintéticos** (RES-07): las pruebas siembran por la API con los ayudantes que ya existen (`InvoicesApi`, `Ledger`, `ClientsApi`, `ProfileApi`) y el agente de E2E. Nada de datos reales en los informes de Lighthouse, que se suben como artefacto.
2. **Producción**: las mediciones se hacen contra `next start`, nunca contra `next dev`.
3. **Sin reintentos que escondan fallos**: Lighthouse se mide una vez por pantalla y forma. Si una medición sale por debajo del umbral por ruido, se mira el informe antes de cambiar nada; no se sube el número de ejecuciones para promediar.
4. **Sin desactivar reglas a ciegas**: cada exclusión de axe nombra la regla y el selector y tiene su línea en el Anexo B (D-03).
5. **Los tokens del prototipo mandan** (CLAUDE.md), con la única salvedad de D-07.
6. **Memoria y puertos** en local (el equipo suele tener menos de 2 GB libres): un worker, puertos 3100, 8000 y 8765 libres y sin tareas anteriores vivas.
7. **Sin trabajo de interfaz nuevo**: no se añaden pantallas ni funciones; los textos nuevos de la interfaz (por ejemplo, una etiqueta que faltaba) van en español.

## 7. Criterios de aceptación (Given-When-Then)

**AC-01 · Emitir factura a dos anchos.** *Given* una persona con el perfil completo y un cliente; *When* emite una factura desde `/facturas` a 390 px y a 1.440 px en Chromium, Firefox y WebKit; *Then* llega al detalle de la factura emitida con su PDF, y en cada paso no hay scroll horizontal, todos los campos tienen etiqueta y axe no encuentra infracciones.

**AC-02 · Subir gasto a dos anchos.** *Given* una persona con sesión; *When* sube un ticket desde `/gastos/nuevo` con el campo de foto (que acepta `capture`), lo revisa y lo registra a 390 y a 1.440 px en los tres motores; *Then* el gasto queda registrado y se ve en `/gastos`, con las mismas comprobaciones que AC-01 en cada paso.

**AC-03 · Ver trimestre a dos anchos.** *Given* una persona con facturas y gastos del trimestre; *When* abre el 303 y el 130 en `/trimestres` a 390 y a 1.440 px en los tres motores; *Then* ve las casillas con sus importes y la lista de documentos de una casilla, con las mismas comprobaciones que AC-01.

**AC-04 · Solo teclado.** *Given* los tres flujos de AC-01 a AC-03; *When* se recorren sin ratón en Chromium a 1.440 px; *Then* se completan igual, cada control que recibe el foco lo muestra (contorno visible) y el orden del foco sigue el orden visual de la pantalla.

**AC-05 · axe en todas las pantallas.** *Given* todas las páginas de `responsive.spec.ts`; *When* se cargan en los seis proyectos; *Then* axe (WCAG 2.1 A y AA) no encuentra ninguna infracción, salvo las excepciones del Anexo B, que nombran regla, selector y motivo.

**AC-06 · Páginas que faltaban.** *Given* `/restablecer` y las seis páginas de detalle con datos sembrados; *When* se cargan en los seis proyectos; *Then* no tienen scroll horizontal, la navegación está en su sitio, todos los campos tienen etiqueta y axe no encuentra infracciones.

**AC-07 · Etiquetas con sesión.** *Given* las páginas con sesión de `responsive.spec.ts`; *Then* todos sus campos visibles tienen etiqueta.

**AC-08 · Anchos intermedios.** *Given* todas las páginas; *When* se cargan en Chromium a 768, 900, 901, 1.280 y 1.439 px; *Then* ninguna tiene scroll horizontal, y la navegación es la barra superior hasta 900 px y la lateral desde 901.

**AC-09 · Lighthouse.** *Given* las pantallas de §5.3; *When* se miden con Lighthouse en móvil y en escritorio; *Then* accesibilidad ≥ 90 y buenas prácticas ≥ 90 en todas, y el rendimiento queda anotado en el informe y en el Anexo B (sin umbral).

**AC-10 · Contraste.** *Given* los tokens de color del tema; *Then* axe no encuentra infracciones de `color-contrast` en ninguna pantalla, y todo token cambiado por D-07 está en el Anexo B con su valor anterior, el nuevo y la proporción de contraste.

**AC-11 · Movimiento reducido.** *Given* `prefers-reduced-motion: reduce` (Playwright `reducedMotion`); *When* se cargan las pantallas con animación (los indicadores giratorios de «Leyendo…» y del estado de un documento en Gastos, y los de «Preparando la respuesta…» y «Consultando tus datos…» del asistente); *Then* ninguna animación dura más de 0,01 s.

**AC-12 · CI.** *Given* un PR; *Then* el trabajo «Accesibilidad y Lighthouse» corre las pruebas de esta spec, sube siempre los informes de Lighthouse y termina en verde, y el trabajo E2E sigue por debajo de su límite.

**AC-13 · Nada más cambia.** *Given* el cambio; *Then* `backend/openapi.json` y `frontend/src/api/schema.d.ts` no cambian, `npm run check:bundle` pasa y las suites que ya existían siguen en verde.

## 8. Criterios de verificación ejecutables

### 8.1 Requisitos previos

Pila de Supabase en marcha, puertos 3100 (`E2E_WEB_PORT`), 8000 y 8765 libres, memoria suficiente para un worker y ninguna tarea anterior viva; `npm --prefix frontend run e2e:install` hecho (los tres navegadores).

### 8.2 Secuencia (desde la raíz; todos terminan con código 0)

```powershell
npm --prefix frontend run lint ; npm --prefix frontend run typecheck ; npm --prefix frontend run test:unit
npm --prefix frontend run build ; npm --prefix frontend run check:bundle
python backend/scripts/export_openapi.py --check ; npm --prefix frontend run gen:api -- --check   # AC-13
E2E_WEB_PORT=3100 npm --prefix frontend exec -- playwright test e2e/responsive.spec.ts --workers=1   # AC-05 a AC-07
E2E_WEB_PORT=3100 npm --prefix frontend run test:a11y -- --workers=1                                # AC-01 a AC-04, AC-08, AC-11
E2E_WEB_PORT=3100 npm --prefix frontend run test:lighthouse -- --workers=1                          # AC-09, AC-10
E2E_WEB_PORT=3100 npm --prefix frontend run test:e2e -- --workers=1                                 # AC-13 (todo lo anterior sigue en verde)
```

**Comando único de la spec** (el de `tasks.json`): `npm --prefix frontend run test:a11y` y `npm --prefix frontend run test:lighthouse`, además de `responsive.spec.ts`.

### 8.3 Correspondencia criterio → prueba (comprobada al cerrar, hito 7)

| Criterio | Prueba |
|---|---|
| AC-01, AC-02, AC-03 | `frontend/e2e/flujos-clave.spec.ts` (los seis proyectos; `checkStep` con axe, etiquetas y scroll en cada paso) |
| AC-04 | `frontend/e2e/flujos-clave.spec.ts` (las tres pruebas «teclado ·», en `chromium-1440`) |
| AC-05, AC-06, AC-07 | `frontend/e2e/responsive.spec.ts`, `helpers/a11y.ts`, `helpers/pages.ts` y `helpers/layout.ts` |
| AC-08 | `frontend/e2e/anchos.spec.ts` |
| AC-09 | `frontend/e2e/lighthouse.spec.ts` y `helpers/lighthouse.ts` |
| AC-10 | `helpers/a11y.ts` (regla `color-contrast`), la auditoría de contraste de `lighthouse.spec.ts` y el Anexo B |
| AC-11 | `frontend/e2e/flujos-clave.spec.ts` (movimiento reducido) |
| AC-12 | `.github/workflows/ci.yml` (trabajo «Accesibilidad y Lighthouse») y `backend/tests/rules/test_ci_workflow.py`, que lo exige |
| AC-13 | `export_openapi --check`, `gen:api --check`, `check:bundle`, `pytest backend/tests -m "not rls"`, la puerta RLS y `test:e2e` |

### 8.4 Definición de hecho

La secuencia termina con código 0 en local y en el CI; el trabajo nuevo está en verde; `tasks.json` actualizado; ADR-0002 y ADR-0010 enlazados; el Anexo B recoge cada corrección, cada excepción de axe y las cifras de Lighthouse; sin datos reales en los artefactos.

## Anexo A · Orden de implementación (un commit por hito)

1. Spec y `tasks.json`. **Hecho** (2026-12-10).
2. `helpers/a11y.ts` y axe en `responsive.spec.ts`; corregir las infracciones que salgan (AC-05, AC-10). **Hecho** (2026-12-10, B.1).
3. Páginas que faltaban, etiquetas con sesión y barrido de anchos (AC-06 a AC-08). **Hecho** (2026-12-10, B.2).
4. `flujos-clave.spec.ts`: los tres flujos a dos anchos, con teclado y con movimiento reducido (AC-01 a AC-04, AC-11). **Hecho** (2026-12-10, B.3).
5. `lighthouse.spec.ts` y el trabajo de CI nuevo (AC-09, AC-12). **Hecho** (2026-12-10, B.4; el CI se verá en el PR).
6. Correcciones hasta los umbrales de Lighthouse y de axe en todos los motores. **Hecho** (2026-12-10, B.5).
7. Mutaciones (quitar una etiqueta, el contorno de foco, un `aria-*`, bajar un contraste, forzar un desbordamiento a 390 px), matriz criterio→prueba y cierre con el CI en verde. **Hecho** (2026-12-10, B.6).

## Anexo B · Decisiones que esta spec deja a la implementación

- El texto exacto de los nombres de las pruebas y la forma de los informes adjuntos.
- Las correcciones concretas de la interfaz, que se anotan aquí por hito: la regla o el criterio, la pantalla y el cambio.
- Las excepciones de axe, si las hay: regla, selector, página y motivo.
- Las cifras de Lighthouse de cada pantalla y forma (accesibilidad, buenas prácticas y rendimiento) en el hito 5 y al cerrar.

## Anexo C · Comprobación manual con lector de pantalla (D-09)

Una vez, al cerrar la spec, con NVDA y Firefox en Windows y con VoiceOver y Safari en macOS o iOS, si hay equipo disponible:

1. **Emitir factura**: el formulario se recorre por sus etiquetas, el error de un campo se anuncia y la factura emitida se anuncia con su número.
2. **Subir gasto**: «Hacer una foto» y «Subir archivo» se anuncian; «Leyendo…» y el resultado de la lectura se anuncian sin mover el foco; la revisión se lee campo a campo.
3. **Ver trimestre**: las casillas se leen con su número, su nombre y su importe; el aviso de borrador orientativo se anuncia.

Se anota aquí quién la pasó, cuándo, con qué combinación y qué encontró; lo que falle se corrige o se abre como trabajo aparte.

**Estado al cerrar (2026-12-10):** pendiente; la pasa la persona o el equipo (D-09: no es una puerta automática).

### B.1 Hito 2 · axe-core en todas las pantallas de `responsive.spec.ts` · 2026-12-10

- **Dependencia:** `@axe-core/playwright` **4.14.1** (devDependency, versión fijada). Usa el `axe-core` 4.14 que ya estaba en el árbol por `eslint-plugin-jsx-a11y`.
- **`frontend/e2e/helpers/a11y.ts`:**
  - `expectNoAxeViolations(page, { label? })` aplica las etiquetas `wcag2a`, `wcag2aa`, `wcag21a` y `wcag21aa` y exige cero infracciones de cualquier impacto.
  - Adjunta el JSON de las infracciones al informe de la prueba.
  - Si falla, da una línea por regla: impacto, cuántos elementos y los dos primeros selectores. Nunca el HTML, que podría llevar datos de la cuenta.
  - Las excepciones solo entran por `AXE_EXCEPTIONS` (regla, selector y motivo). Está **vacía**: no hizo falta ninguna.
- **`responsive.spec.ts`:** axe en las 3 páginas sin sesión y en las 18 con sesión, en los seis proyectos.
- **Medición:** en Chromium a 390 y 1.440 px solo salió **una infracción**, en `/admin/cuentas`.
  - **Regla:** `label-content-name-mismatch` (`serious`, WCAG 2.5.3 «etiqueta en el nombre»), en los botones «Cambiar rol» de cada cuenta.
  - **Causa:** su nombre accesible era «Cambiar el rol de <correo>», que no contiene el texto visible «Cambiar rol». Quien maneja la interfaz por voz diría «Cambiar rol» y no lo encontraría.
  - **Corrección** (`components/admin/account-actions.tsx`): el nombre accesible pasa a «Cambiar rol de <correo>», en el botón y en su grupo. El texto visible no cambia.
  - **Pruebas:** `admin.spec.ts` actualiza los tres localizadores con ese nombre.
  - **Otras pantallas:** ningún otro problema. Ni contraste (los tokens del prototipo cumplen AA: D-07 no cambia ninguno) ni etiquetas, nombres, landmarks o idioma.
- **Resultados:**
  - `responsive.spec.ts` en los seis proyectos: **147 de 147**.
  - `admin.spec.ts` en los seis proyectos: 66 correctas y 15 omitidas (las que ya solo corrían en un proyecto).
  - `lint`, `typecheck`, `test:unit` (511), `build` y `check:bundle`: código 0.
  - `backend/openapi.json` y `schema.d.ts`: sin cambios.
- **Mutaciones:** **4 de 4 detectadas** por axe en Chromium a 1.440 px, recompilando la web en cada una:
  - `<html>` sin `lang`;
  - `--color-ink-soft` aclarado a `#b4bcc2`, que falla el contraste en `/inicio`;
  - el nombre accesible antiguo de «Cambiar rol»;
  - la navegación con `aria-hidden` y enlaces enfocables.
- **Pendiente para hitos siguientes:**
  - Las páginas de detalle y `/restablecer` (hito 3).
  - Las páginas con datos sembrados: las de esta pasada son las de las cuentas del worker, casi vacías. Los flujos clave del hito 4 miden axe con datos.
  - El tiempo del trabajo E2E del CI, que ya rozaba su límite: se vigila en el hito 5, que mueve pruebas al trabajo nuevo (D-08).

### B.2 Hito 3 · Páginas de detalle, etiquetas con sesión y anchos intermedios · 2026-12-10

- **`frontend/e2e/helpers/pages.ts`** (nuevo): las listas `ANONYMOUS_PAGES` y `SIGNED_IN_PAGES`, `NAV_BREAKPOINT` (901) y `expectShellInPlace(page, width)` (la comprobación de la barra que antes estaba dentro de `responsive.spec.ts`). Las comparten `responsive.spec.ts` y `anchos.spec.ts`.
- **`responsive.spec.ts`:**
  - **Etiquetas con sesión (AC-07):** las 18 páginas con sesión pasan por `expectPageReady`: título, sin scroll horizontal, la barra en su sitio, todos los campos etiquetados y axe.
  - **Páginas de detalle (AC-06)**, con datos sembrados en cada prueba y los fixtures que ya había:
    - `/facturas/[id]`: una factura emitida con `biller`.
    - `/gastos/registrados/[id]`: un gasto de `ledger`.
    - `/gastos/[id]`: un documento subido por el agente de E2E (`fixture:invoice_ok`), esperando a «Lectura completa».
    - `/cartera/[ownerId]` y `/cartera/[ownerId]/facturas/[id]`: invitación aceptada por el gestor con `gestor`.
    - `/admin/conocimiento/[id]`: un borrador con etiqueta única de `AdminApi`, que se descarta al terminar.
  - **`/restablecer`:** sin enlace lleva a `/recuperar?aviso=enlace`, que se mide; con el enlace del correo (alta, recuperación y Mailpit) se mide el formulario «Elige una contraseña nueva».
- **`frontend/e2e/anchos.spec.ts`** (nuevo, AC-08):
  - Solo en `chromium-1440`: en los demás proyectos se omite con su motivo.
  - Las 21 páginas de las listas se recorren a 768, 900, 901, 1.280 y 1.439 px de ancho y 900 de alto, recargando en cada ancho. En cada uno: sin scroll horizontal y con la barra superior hasta 900 px y la lateral desde 901.
  - Una prueba más hace lo mismo con datos: el detalle de una factura a un cliente de la UE, el de un gasto con un concepto largo, y Gastos y Facturas con filas. Cubre el cambio de tarjetas a tabla que W-003 dejó sin probar.
- **Interfaz:** **sin cambios**. Ninguna página de detalle ni ningún ancho intermedio tuvo scroll horizontal, campos sin etiqueta ni infracciones de axe.
- **Resultados:**
  - `responsive.spec.ts` y `anchos.spec.ts` en los seis proyectos: **205 correctas** y 110 omitidas (el barrido fuera de `chromium-1440`).
  - `lint` y `typecheck`: código 0.
- **Mutaciones:** **4 de 4 detectadas** en Chromium a 1.440 px, recompilando la web:
  - **Desbordamiento solo entre 1.200 y 1.300 px:** lo detecta `anchos.spec.ts`, y `responsive.spec.ts` sigue pasando, que es lo que se quería probar.
  - **Barra lateral desde 1.000 px:** la detecta `anchos.spec.ts` a 901 px.
  - **Campo de anotación sin etiqueta** en la factura que ve el gestor.
  - **Imagen sin texto alternativo** en el detalle de factura.
- **Mutaciones descartadas por equivalentes:**
  - Un `aria-labelledby` a un id inexistente: axe no lo marca en una `<section>`.
  - `role="presentation"` en la lista de estados: el `aria-label` de la lista lo anula según las reglas de conflicto de ARIA.
- **Lo que queda para el hito 5:** el trabajo E2E del CI corre estas pruebas en sus seis proyectos y añade unos minutos; el hito 5 mueve `anchos.spec.ts` al trabajo nuevo (D-08).

### B.3 Hito 4 · Flujos clave de principio a fin, teclado y movimiento reducido · 2026-12-10

- **`frontend/e2e/flujos-clave.spec.ts`** (nuevo). En cada paso, `checkStep` espera al `<title>` (Next.js lo pone al terminar una navegación del cliente), comprueba que no hay scroll horizontal y que todos los campos tienen etiqueta, y pasa axe.
  - **AC-01 · Emitir factura**, en los seis proyectos: `/facturas`, «Nueva factura» con cliente, base y concepto, y la vista previa con el ámbito. Después `settle` y «Emitir factura». En el detalle, «Factura AAAA-N» y «Descargar PDF», cuyo enlace devuelve un PDF.
  - **AC-02 · Subir gasto**, en los seis proyectos (US-011):
    - En `/gastos`, el campo de foto lleva `capture="environment"` y `accept="image/*"`.
    - Se sube **por ese campo** un PNG que lee el agente de E2E (`invoice_ok`) y se abre «Revisar».
    - Con la revisión quieta (`settle`), «Registrar gasto» y la fila de Nubesoft S.L. en «Gastos registrados».
  - **AC-03 · Ver trimestre**, en los seis proyectos: una factura nacional del trimestre. En el 303 se abre la casilla **07** (base al 21 %) con su enlace a la factura, y después el 130 por la navegación «Modelo».
  - **AC-04 · Solo teclado**, en `chromium-1440` (D-05): los tres flujos sin un solo clic.
    - **Cómo se avanza:** `tabTo` pulsa Tab hasta el control.
    - **Foco visible:** compara su estilo con el de reposo. En el campo de foto oculto se mira su etiqueta-botón.
    - **Orden:** comprueba que sigue el visual, más abajo o en la misma fila y a la derecha.
    - **Factura:** el cliente se elige con las flechas y se emite con Intro.
    - **Gasto:** «Hacer una foto» con Intro abre el selector de archivos; luego «Revisar» y «Registrar gasto» con Intro.
    - **Trimestre:** la casilla se abre con Intro sobre su `summary`, y el 130 con Intro sobre su enlace.
  - **AC-11 · Movimiento reducido**, en Chromium:
    - **Control sin preferencia:** con «Leyendo…» en pantalla (`delay=6000`), el indicador gira más de 0,1 s por vuelta; así se comprueba que la prueba mide algo.
    - **Con `reduce`:** el mismo indicador dura ≤ 0,01 s.
    - **Sin el asistente:** no se usa, porque su presupuesto de envíos por cuenta ya está en 19 de 20.
- **Defecto corregido en la interfaz** (WCAG 2.4.7, foco visible), en `components/documents/upload-panel.tsx`:
  - **El fallo:** los botones «Elegir archivos» y «Hacer una foto» no enseñaban el foco del teclado.
  - **La causa:** el foco del `input` oculto se pinta en su etiqueta con `peer-focus-visible:outline-2 outline-action`, pero la etiqueta lleva `buttonVariants`, que incluye `outline-none`. En Tailwind v4 eso deja el estilo del contorno en `none`, aunque tenga grosor y color.
  - **La corrección:** añadir `peer-focus-visible/…:outline-solid`. No cambia nada con ratón.
  - **Por qué no se vio antes:** lo encontró la prueba de teclado. axe no lo ve, porque no mide el foco.
- **Ajustes de la batería:**
  - **`expectEveryFieldLabelled`** (`helpers/layout.ts`, compartido con W-001 y W-002) acepta como etiquetado un campo con `labels`, con un `<label for>` con su id o dentro de un `<label>`, que es la misma definición de HTML.
    - **Motivo:** WebKit a 1.440 px devolvió `labels` vacía dos veces, en la revisión del gasto y en el formulario de factura, con el `<label for>` en su sitio. Chromium, Firefox y axe no lo vieron.
    - **Sigue detectando:** la mutación del campo de anotación sin etiqueta (B.2) sigue fallando, comprobado de nuevo.
  - **`settle`** antes de emitir la factura (un clic se colgó una vez en Firefox a 390 px con la petición de la vista previa a medias) y antes de medir la revisión del gasto, que se refresca sola mientras se lee.
  - **Errores de mi prueba**, corregidos en la prueba: la vista previa enseña el ámbito y no el nombre del cliente, y la base al 21 % es la casilla 07, no la 01.
- **Resultados:**
  - `flujos-clave.spec.ts` en los seis proyectos: **32 correctas** y 19 omitidas: el teclado fuera de `chromium-1440` y el movimiento reducido fuera de Chromium.
  - WebKit, dos repeticiones de `flujos-clave.spec.ts` y `responsive.spec.ts`: **131 correctas**.
  - `gastos-subida.spec.ts` en Chromium: 23 correctas.
  - `lint`, `typecheck`, `build` y `check:bundle`: código 0.
- **Mutaciones:** **6 de 6 detectadas**, recompilando la web:
  - «Emitir factura» con `tabIndex={-1}`;
  - el `:focus-visible` global sin contorno;
  - los botones de subida sin `outline-solid` (el defecto corregido);
  - el campo de foto sin `capture`, a 390 px;
  - la hoja del 303 con `min-width` de 640 px, a 390 px;
  - sin las dos protecciones de movimiento reducido (la regla global y `motion-reduce:animate-none`).

  Quitar solo la regla global es equivalente, porque el indicador ya lleva `motion-reduce:animate-none`.

### B.4 Hito 5 · Lighthouse desde Playwright y trabajo de CI «Accesibilidad y Lighthouse» · 2026-12-10

- **Dependencia:** `lighthouse` **13.8.0** (devDependency fijada; Node ≥ 22.19, el CI usa Node 24).
- **`frontend/e2e/helpers/lighthouse.ts`:**
  - **Cómo mide:** `audit(url, forma, nombre, sesión)` lanza un Chromium con **contexto persistente**, que es el contexto por defecto, y con puerto de depuración. Le añade las cookies de la sesión, porque Lighthouse abre su pestaña en ese contexto. Mide accesibilidad, buenas prácticas y rendimiento con el perfil móvil (390×844) o de escritorio (1.440×900).
  - **Qué guarda:** el informe HTML y JSON en `test-results/lighthouse/`. Devuelve las notas y la ruta final medida.
  - **Umbrales:** `THRESHOLDS = { accessibility: 90, bestPractices: 90 }` (D-01).
  - **Si falla:** `failedAudits` nombra las reglas que no pasan, sin datos de la cuenta.
- **`frontend/e2e/lighthouse.spec.ts`** (AC-09), solo en `chromium-1440`:
  - **Pantallas:** las nueve de §5.3, en móvil y en escritorio: `/login` sin sesión y, con la sesión de la cuenta del worker, `/inicio`, `/facturas`, `/gastos`, `/gastos/nuevo`, `/trimestres`, `/trimestres?model=130`, una factura recién emitida y un documento en revisión que lee el agente de E2E.
  - **Comprobaciones:** que lo medido es la pantalla pedida (sin sesión acabaría en `/login` y también sacaría 100) y los umbrales.
  - **Resultado:** las notas van anotadas en el informe de la prueba.
- **Separación de las baterías** (D-08), sin variables de entorno en los scripts, que no se escriben igual en Windows y en Linux:
  - **Configuración:** `playwright.config.ts` define `A11Y_SPECS` (`flujos-clave`, `anchos` y `lighthouse`). Si se carga a través de `playwright.a11y.config.ts` (o con `PW_SUITE=a11y`), los proyectos solo recogen esas specs; si no, las ignoran. `playwright.a11y.config.ts` solo reexporta la configuración.
  - **Scripts:** `npm run test:a11y` corre los flujos y los anchos; `npm run test:lighthouse` corre Lighthouse en `chromium-1440`.
  - **`test:e2e`:** no cambia de comando, pero ya no recoge esas specs (`playwright test --list` no las nombra).
- **CI:** trabajo nuevo `a11y`, «Accesibilidad y Lighthouse», con el mismo montaje que el E2E: pila local, `npm ci` y los tres navegadores.
  - **Pasos:** `test:a11y` y `test:lighthouse`, con 40 minutos de límite.
  - **Artefactos:** sube **siempre** el artefacto `lighthouse` (14 días) y el informe de Playwright solo si falla.
  - **Merge:** está **pendiente de que la persona lo marque como obligatorio** en la protección de `main`, junto a «RLS (NFR-06)».
  - **Primera ejecución:** el CI de verdad se ve al abrir el PR.
- **Resultados en local** (dos pasadas completas):
  - **Accesibilidad y buenas prácticas:** **100 en todas las pantallas y formas**, en las dos pasadas.
  - **Rendimiento (sin umbral):**
    - **Segunda pasada:** entre 79 y 100.
    - **Más bajas:** `/trimestres` (81) y `/trimestres?model=130` (79) en escritorio, y `/gastos/[id]` en revisión (84 en escritorio).
    - **Variación entre pasadas:** de hasta ±17 puntos sin cambios (`/gastos` en escritorio, de 82 a 99; `/trimestres` en escritorio, de 98 a 81). Esto confirma que D-01 hizo bien en no hacerlo bloqueante.
  - **Otras baterías:** `test:a11y` dio 54 correctas (32 de flujos en los seis proyectos y 22 de anchos), y `lint` y `typecheck` terminaron con código 0.
  - **`ci.yml`:** es YAML válido, con seis trabajos.
- **Mutaciones:** 2 de 2 detectadas.
  - **Umbral imposible** (accesibilidad 101): falla con «accesibilidad 100».
  - **Sin las cookies de la sesión:** falla porque Lighthouse midió `/login?next=/inicio` en lugar de `/inicio`.
- **Hito 6:** no hay ninguna corrección de Lighthouse pendiente, porque todo está en 100. Queda solo lo que salga del primer CI en Linux de los tres motores.

### B.5 Hito 6 · Lo que reveló el CI en Linux · 2026-12-10

- **Primera ejecución** del PR #5 (run 48568189990, sobre `d66f8d2`): cinco trabajos en verde, entre ellos «Accesibilidad y Lighthouse» (7 min) y «E2E: Playwright» (39 min), y «Backend: API y reglas» en rojo.
- **La causa no estaba en la interfaz.** La guarda `backend/tests/rules/test_ci_workflow.py` (SPEC-W-001 §8.4) esperaba cinco trabajos y una sola subida condicionada. Se corrigió en `69c8919`:
  - admite el trabajo `a11y` y sus dos subidas (Lighthouse siempre, Playwright si falla);
  - exige que todo paso condicionado sea una subida de artefactos;
  - el README documenta el sexto trabajo.
- **Segunda ejecución** (run 48611117999, sobre `69c8919`): **los seis trabajos en verde**.
  - «Accesibilidad y Lighthouse» tardó 7 min, «E2E: Playwright» 35 min, «Backend: API y reglas» 7 min y «RLS (NFR-06)» 3 min.
  - axe y Lighthouse pasaron en Ubuntu sin ningún cambio en la interfaz: **no hubo correcciones de accesibilidad en este hito**.
- **Fallo mío del hito 5:** no ejecuté la suite de backend después de tocar `ci.yml`. La guarda hizo su trabajo.

### B.6 Hito 7 · Mutaciones finales y cierre · 2026-12-10

- **Mutaciones sobre el código final**, recompilando la web en cada una, en los motores que no se habían probado. **4 de 4 detectadas:**
  - **Contraste** (`--color-ink-soft` aclarado a `#b4bcc2`) → `responsive.spec.ts` en `/inicio` en **webkit-390**, con `color-contrast` de axe.
  - **Campo sin etiqueta** («Serie» del formulario de factura con otro `id`) → `flujos-clave.spec.ts` AC-01 en **firefox-390**, con «campos sin etiqueta asociada».
  - **Foco invisible** (el `:focus-visible` global sin contorno) → «teclado · ver trimestre» en chromium-1440.
  - **Lighthouse por la interfaz**, con tres defectos juntos en `/login` (sin `lang`, contraste aclarado y zoom bloqueado con `userScalable: false`) → accesibilidad **85** en móvil y escritorio, por debajo del umbral.
- **Supervivientes informativas** (Lighthouse, por diseño):
  - sin `lang`, `/login` saca **96**;
  - sin `lang` y con el contraste aclarado, **91**.

  El 90 del charter tolera defectos reales. Por eso la puerta estricta es axe (D-03), que detecta los dos (hitos 2 y 4, y la mutación de WebKit de arriba), y Lighthouse es la medida del charter, no la red fina.
- **Descartada por inválida:** quitar las etiquetas de `/login` rompía el inicio de sesión de las fixtures, que rellenan por etiqueta, así que fallaba por otro motivo.
- **Total de la spec:** 20 mutaciones detectadas (4 + 4 + 6 + 2 + 4), 3 equivalentes anotadas y 2 supervivientes de Lighthouse explicadas.
- **Matriz §8.3:** comprobada prueba a prueba.
- **Secuencia §8.2:** en verde en el CI (run 48611117999), que ejecuta cada comando, y en local en los hitos 2 a 5.
- **Pendientes de la persona, no bloqueantes:**
  - marcar «Accesibilidad y Lighthouse» como comprobación obligatoria en la protección de `main` (D-08);
  - la comprobación manual con lector de pantalla del Anexo C (D-09).

### B.7 Tercer CI del PR #5 · el 404 intermitente de `auth.spec.ts` · 2026-12-10

- **Run 48636547732**, sobre `2ad723d`, que solo cambia la spec y `tasks.json`. Cinco trabajos en verde y «E2E: Playwright» en rojo por `auth.spec.ts`:
  - «cerrar sesión» en webkit-1440: falla también en el reintento, con tres `Failed to load resource: 404` en `/login`;
  - «restablecer la contraseña» en chromium-1440: pasa en el reintento, con dos en `/`.
- **Es el intermitente de SPEC-W-009 y SPEC-W-012**, ajeno a esta spec.
  - **Lectura corregida:** `(en …)` es la **ruta del recurso** que dio 404, no la página. El 404 es de `/login` al cerrar sesión y de `/` al entrar.
  - **Qué no se sabe:** si era la petición RSC (`?_rsc`) o la página entera.
- **Diagnóstico añadido** (`watchBrowserErrors`, en `e2e/helpers/fixtures.ts`): cada «Failed to load resource» lleva la lista de respuestas con estado ≥ 400 de la prueba, como `404 /login?_rsc`.
  - **Sin datos sensibles:** sin dominio y sin la query (solo `?…` o `?_rsc`), así que no se registran códigos, tokens ni firmas.
  - **Prueba:** `browser-errors.spec.ts` lo fija con una imagen inexistente en Chromium y WebKit; Firefox no escribe ese 404 en la consola y se omite.
  - **Mutación:** detectada, porque sin anotar las respuestas la prueba falla.
- **En local:** las dos pruebas pasan 3 de 3 en chromium-1440 y webkit-1440, y no se reproduce.
- **Qué queda:** relanzar el trabajo. Cuando vuelva a salir con la ruta y la query, se arregla en un cambio aparte.

### B.8 Cuarto CI del PR #5 · el diagnóstico rompió un error esperado · 2026-12-11

- **Qué pasó** (run 48658196641, commit 19e3737): «E2E: Playwright» en rojo por la prueba de «Reintentar» de `chat.spec.ts`. Esta prueba provoca un 503 en `/asistente/enviar` a propósito y lo declara en `expectedBrowserErrors` con un patrón anclado en `(en /asistente/enviar)`. La lista de B.7 cambió el final del texto y el patrón dejó de casar.
  - **Por qué no lo vi en local:** solo pasé `browser-errors.spec.ts` y `auth.spec.ts`, no la suite entera.
- **Arreglo** (`e2e/helpers/fixtures.ts`): los errores esperados se comparan con el texto sin la lista (`withoutFailedResponses`). El diagnóstico ya no cambia qué cuenta como error, y el mensaje del fallo sigue llevando la lista.
- **Comprobado:**
  - La prueba de «Reintentar» pasa en chromium-1440 y webkit-1440.
  - **Mutación:** sin el arreglo, la prueba falla con el mismo mensaje del CI.
  - `browser-errors.spec.ts`: 25 pasan y 2 se omiten.
- **Qué queda:** el 404 intermitente de B.7 no salió en esta ejecución; sigue pendiente de que vuelva a aparecer con la lista.

### B.9 Quinto CI del PR #5 · el E2E se canceló por tiempo · cierre con excepción · 2026-12-11

- **Qué pasó** (run 48733114964, commit af6025f): cinco trabajos en verde, entre ellos «Accesibilidad y Lighthouse» y «RLS (NFR-06)». «E2E: Playwright» se canceló al llegar a su `timeout-minutes: 40` y no dio resultado.
- **Por qué:** el trabajo E2E ya no tiene margen. Tardó 35 min en el run 48611117999, 39 en el 48636547732, 39 en el 48658196641 y más de 40 en este. No se ha leído el log, así que no se sabe si hubo reintentos o alguna prueba colgada.
- **Decisión de la persona (2026-12-11):** cerrar la spec sin relanzar el CI. Es una **excepción** a la definición de hecho, que pide el CI en verde.
- **Qué está verificado sobre af6025f:**
  - En el CI: AC-01 a AC-04 y AC-08 a AC-11 (`test:a11y` y `test:lighthouse`).
  - En local: el arreglo de B.8 y `browser-errors.spec.ts`.
- **Qué no está verificado sobre af6025f:**
  - `responsive.spec.ts` (AC-05 a AC-07) y la suite completa `test:e2e` (AC-13). Su último verde en el CI es el de 69c8919 (run 48611117999).
  - Desde 69c8919 solo cambiaron `e2e/helpers/fixtures.ts` (diagnóstico y `withoutFailedResponses`), `browser-errors.spec.ts` y la documentación. Ninguno de esos cambios toca la interfaz.
- **Deuda abierta:**
  - El próximo CI de `main` o del siguiente PR tiene que pasar el E2E.
  - Subir el `timeout-minutes` del trabajo E2E (D-08): hecho, subido a 60 (B.10).
  - El 404 intermitente de B.7 sigue pendiente.

### B.10 Límite del trabajo E2E a 60 minutos · 2026-12-11

- **Cambio** (`.github/workflows/ci.yml`): el `timeout-minutes` del trabajo «E2E: Playwright» pasa de 40 a 60, a petición de la persona, para relanzar el CI sin la excepción de B.9.
  - **Motivo:** el trabajo tardó 35, 39, 39 y más de 40 minutos en los cuatro últimos CI.
  - **Tope:** 60 es el máximo que permite la guarda `test_every_job_has_a_timeout_and_every_run_step_declares_its_shell` de `backend/tests/rules/test_ci_workflow.py`. Si vuelve a acercarse, la salida es repartir pruebas entre trabajos, no subir más.
  - «Accesibilidad y Lighthouse» se queda en 40, porque tarda unos 8 minutos.
- **Resultado del CI** (run 48745545941, commit 0ecf9ab):
  - El E2E tardó 34,7 minutos, dentro del límite.
  - 1.434 pruebas pasan, 39 se omiten (las de siempre), 1 falla y 1 pasa al reintentar.
  - Las dos son `auth.spec.ts:204`, «cerrar sesión…», en chromium-1440 y webkit-1440, con `404 /login?_rsc`: el intermitente de B.7, ya con la lista de respuestas. Se resuelve en B.11.
  - Los otros cinco trabajos, en verde.

### B.11 El 404 de B.7 era una precarga del router · 2026-12-11

- **Decisión de la persona:** arreglarlo aquí, en B.11, y no en una spec aparte.
- **En local** (build de producción, Supabase en marcha):
  - La prueba repetida 30 veces (15 en chromium-1440 y 15 en webkit-1440): pasan todas, no se reproduce.
  - En la traza, cuando sale bien, el navegador nunca pide `/login?_rsc`: la respuesta de la acción `logout` ya trae `/login` (`x-action-redirect: /login;push`).
- **Cómo contesta el servidor a `/login`** según las cabeceras del router de Next.js 16.4 (con `cacheComponents` y `partialPrefetching`):

  | Petición | Respuesta |
  |---|---|
  | Navegación (`RSC: 1`) | 200 |
  | Árbol de rutas (`Next-Router-Segment-Prefetch: /_tree`) | 200 |
  | Precarga sin segmento (`Next-Router-Prefetch: 1`) | **404** |

  - Es el protocolo de precarga, no un fallo: la navegación pide después la página de verdad y llega. La prueba del CI llegó a `/login` y la cookie desapareció; solo falló el vigilante de la consola.
  - La prueba nueva reproduce en local el mensaje exacto del CI: «Failed to load resource: … 404 … (en /login; respuestas con error: 404 /login?_rsc)».
- **Arreglo** (`e2e/helpers/fixtures.ts`, `watchBrowserErrors`):
  - Deja de contar un «Failed to load resource» solo si su recurso es una respuesta 404 a una petición con `Next-Router-Prefetch`. Basta con que lleve la cabecera la petición o una de su cadena de redirecciones.
  - Cuenta, igual que antes, un 404 sin esa cabecera, cualquier otro estado y cualquier otro mensaje.
  - La cabecera se lee con `headers()`, que es síncrono. Con `allHeaders()` la lectura de los errores podía llegar antes que la cabecera. Además, Chromium no repite la cabecera en el salto redirigido, por eso se mira la cadena.
- **Pruebas** (`browser-errors.spec.ts`, dos nuevas):
  - «el 404 con que Next contesta a una precarga del router no cuenta»: un `fetch` de `/login?_rsc=…` con `RSC` y `Next-Router-Prefetch`;
  - «un 404 RSC que no es una precarga sigue contando»: `/no-existe-e2e?_rsc=…` con `RSC`.
  - Pasan en Chromium y WebKit. Firefox no escribe esos 404 en la consola y se omiten, como la prueba de la imagen.
- **Mutaciones** (las dos detectadas en chromium-1440 y webkit-1440):
  - Sin el filtro, falla la primera.
  - Con el filtro ensanchado a cualquier 404 con `?_rsc`, falla la segunda.
- **Sin cambios en el resto:** `auth.spec.ts`, `chat.spec.ts` (incluidos sus errores esperados) y `responsive.spec.ts` en chromium-1440 y webkit-1440: 131 pasan y 1 se omite (la de siempre).
- **Límite:** no he visto las cabeceras exactas de la petición del CI. Que era una precarga lo confirma el siguiente CI, si el 404 deja de tumbar `auth.spec.ts`.

