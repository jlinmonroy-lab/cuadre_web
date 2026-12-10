// SPEC-W-015 · La administración de punta a punta: cuentas (AC-05, AC-07, AC-11), la base de conocimiento (AC-12 a AC-17, AC-19 a AC-21), los permisos (AC-04) y el aspecto
// en los tres motores y a 390 y 1.440 px (AC-25).
//
// Reglas heredadas: ninguna prueba toca a Alicia, a Gina ni a Adán (los comparten todos los workers); las de cuentas trabajan con una cuenta de `usuario` NUEVA por
// prueba (`member`, con correo único); las de documentos usan títulos con una etiqueta única y ninguna cuenta cifras absolutas (un retirado no se borra, RES-03).
//
// La base de conocimiento es GLOBAL (una sola instantánea para el agente): las pruebas que PUBLICAN o RETIRAN piden el fixture `kbExclusive`, que toma un cerrojo entre
// procesos (D-26) y al terminar retira lo suyo; las que solo crean y descartan borradores usan `kb`, que no lo necesita. Esas pruebas se hacen a 1.440 px: publicar a
// 390 px no añadiría nada (la maquetación del borrador y de la lista ya la cubren las pruebas de todos los proyectos).
//
// El agente es el servidor de agentes de E2E (`backend/tests/agents/e2e_server.py`): acepta toda instantánea salvo que el texto de un documento lleve un marcador
// `[[kb:unavailable|rejected|invalid_ack;times=N]]`, que lo hace fallar `N` veces con ese documento (sin `times`, siempre). Es lo que permite ver «Pendiente de sincronizar»
// y que «Reintentar» recupere al agente sin tocar el servidor.
import { randomUUID } from "node:crypto";

import { expect, type APIRequestContext, type BrowserContext, type Locator, type Page } from "@playwright/test";

import { AdminApi } from "./helpers/admin";
import { API_URL, FIRST_PASSWORD, PEOPLE } from "./helpers/env";
import { settle, test as base } from "./helpers/fixtures";
import { acquireKbLock } from "./helpers/kb-lock";
import { expectEveryFieldLabelled, expectNoHorizontalScroll } from "./helpers/layout";
import { fillLogin, signUpAndConfirm, uniqueEmail } from "./helpers/session";

const ADMIN = PEOPLE.adan.email;
const closeQuietly = (context: BrowserContext) => context.close().catch(() => undefined);

type Kb = { tag: string; title: (name: string) => string; api: AdminApi };
type Member = { email: string; name: string; page: Page };

function makeKb(request: APIRequestContext): Kb {
  const tag = `E2E-KB-${randomUUID().slice(0, 8)}`;
  return { tag, title: (name) => `${tag} ${name}`, api: new AdminApi(request, API_URL) };
}

const test = base.extend<{ kb: Kb; kbExclusive: Kb; member: Member }>({
  // Borradores solamente: no entran en la instantánea del agente, así que no hace falta el cerrojo.
  kb: async ({ request }, use) => {
    const kb = makeKb(request);
    await use(kb);
    await kb.api.cleanup(kb.tag);
  },
  // Publica o retira: una sola prueba a la vez en toda la batería. El tiempo de espera del fixture cubre la cola de los seis proyectos.
  kbExclusive: [
    async ({ request }, use) => {
      const release = await acquireKbLock();
      const kb = makeKb(request);
      try {
        await use(kb);
      } finally {
        try {
          await kb.api.cleanup(kb.tag);
        } finally {
          release();
        }
      }
    },
    { timeout: 290_000 },
  ],
  // Una cuenta de `usuario` nueva, con su propio contexto y su sesión, para que el administrador la promueva, la suspenda y la reactive sin tocar a nadie más.
  member: async ({ browser }, use, testInfo) => {
    const { baseURL, viewport, locale, timezoneId } = testInfo.project.use;
    const context = await browser.newContext({ baseURL, viewport, locale, timezoneId });
    const page = await context.newPage();
    const email = uniqueEmail(`admin-${testInfo.project.name}`);
    const name = `Cuenta ${randomUUID().slice(0, 8)}`;
    await signUpAndConfirm(page, { name, email });
    await use({ email, name, page });
    await settle(page);
    await closeQuietly(context);
  },
});

const desktopOnly = (name: string) => name.endsWith("-1440");

/** El campo visible con esa etiqueta: tras una navegación del cliente Next deja la pantalla anterior oculta en el DOM, con sus mismos campos. */
const field = (page: Page, label: string): Locator => page.getByLabel(label, { exact: true }).locator("visible=true");
const sync = (page: Page): Locator => page.getByRole("region", { name: "Sincronización con el asistente" });
const notice = (page: Page): Locator => page.getByRole("status");
const accountsOf = (email: string) => `/admin/cuentas?q=${encodeURIComponent(email)}`;

/** Los diálogos del navegador (alert, confirm, prompt) que se abran: la administración no usa ninguno (AC-11). */
function watchDialogs(page: Page): string[] {
  const seen: string[] = [];
  page.on("dialog", (dialog) => {
    seen.push(dialog.message());
    void dialog.dismiss();
  });
  return seen;
}

// El texto de un documento tal como lo escribiría un administrador, con HTML, un script, varias líneas y un tabulador: se guarda y se enseña tal cual (D-23, D-24).
const BODY = "Primera línea con <b>etiqueta</b> y <script>window.__xss = 1</script>\nSegunda línea\n\n\tCuarta con tabulador";

// --- Cuentas ----------------------------------------------------------------------------------------------------------------------------

test.describe("cuentas", () => {
  test.setTimeout(120_000);

  test("AC-11 · las confirmaciones de la fila llevan el foco, Escape y Cancelar lo devuelven y no hay diálogos del navegador", async ({ pageAs, member }) => {
    const page = await pageAs("adan");
    const dialogs = watchDialogs(page);
    await page.goto(accountsOf(member.email));

    const roleButton = page.getByRole("button", { name: `Cambiar el rol de ${member.email}` });
    await roleButton.click();
    const select = page.getByRole("combobox", { name: "Nuevo rol" });
    await expect(select, "el foco empieza en el selector").toBeFocused();
    await expect(select, "sin valor por defecto").toHaveValue("");
    const confirm = page.getByRole("button", { name: "Confirmar cambio" });
    await expect(confirm, "desactivado hasta elegir").toBeDisabled();
    await expect(select.getByRole("option")).toHaveText(["Elige el rol", "Gestor", "Administrador"]); // solo los dos roles distintos del actual
    await select.selectOption("gestor");
    await expect(confirm).toBeEnabled();
    await page.keyboard.press("Escape");
    await expect(select).toHaveCount(0);
    await expect(roleButton, "Escape devuelve el foco al botón de origen").toBeFocused();

    await roleButton.click();
    await page.getByRole("button", { name: "Cancelar" }).click();
    await expect(roleButton, "Cancelar devuelve el foco al botón de origen").toBeFocused();

    const suspendButton = page.getByRole("button", { name: `Suspender la cuenta de ${member.email}` });
    await suspendButton.click();
    await expect(page.getByRole("button", { name: "Sí, suspender" }), "suspender lleva el foco en «Confirmar»").toBeFocused();
    await page.keyboard.press("Escape");
    await expect(suspendButton).toBeFocused();

    await expectNoHorizontalScroll(page);
    await expectEveryFieldLabelled(page);
    expect(dialogs, "diálogos del navegador").toEqual([]);

    // La fila propia no ofrece acciones.
    await settle(page);
    await page.goto(accountsOf(ADMIN));
    await expect(page.getByText("Tu cuenta: no puedes cambiar tu propio rol ni tu estado.").locator("visible=true")).toBeVisible(); // tarjeta u tabla: una va oculta
    await expect(page.getByRole("button", { name: new RegExp(`${ADMIN}`) })).toHaveCount(0);
  });

  test("AC-05, AC-07 · promover a gestor rige en su siguiente petición; suspender cierra su sesión y reactivar la devuelve", async ({ pageAs, member }) => {
    const page = await pageAs("adan");
    await page.goto(accountsOf(member.email));

    // Es autónoma: la cartera del gestor no es suya.
    await member.page.goto("/cartera");
    await expect(member.page).toHaveURL("/403");

    // Promover a gestor: el aviso, y su siguiente petición ya es de gestora.
    await page.getByRole("button", { name: `Cambiar el rol de ${member.email}` }).click();
    await page.getByRole("combobox", { name: "Nuevo rol" }).selectOption("gestor");
    await page.getByRole("button", { name: "Confirmar cambio" }).click();
    await expect(page.getByText("Rol cambiado a gestor.")).toBeVisible();
    await expect(page.getByRole("button", { name: `Cambiar el rol de ${member.email}` }), "tras el éxito el foco vuelve al botón").toBeFocused();
    await member.page.goto("/cartera");
    await expect(member.page).toHaveURL("/cartera");

    // Suspender: su siguiente petición cierra la sesión con el aviso.
    await page.getByRole("button", { name: `Suspender la cuenta de ${member.email}` }).click();
    await page.getByRole("button", { name: "Sí, suspender" }).click();
    await expect(page.getByText("Cuenta suspendida.")).toBeVisible();
    await member.page.goto("/cartera");
    await expect(member.page).toHaveURL(/\/login/);
    await expect(member.page.getByText("Tu cuenta está suspendida y no puedes acceder.")).toBeVisible();

    // Reactivar: vuelve a iniciar sesión, ya como gestora.
    await page.getByRole("button", { name: `Reactivar la cuenta de ${member.email}` }).click();
    await expect(page.getByRole("button", { name: "Sí, reactivar" })).toBeFocused();
    await page.getByRole("button", { name: "Sí, reactivar" }).click();
    await expect(page.getByText("Cuenta reactivada.")).toBeVisible();
    await member.page.goto("/login");
    await fillLogin(member.page, member.email, FIRST_PASSWORD);
    await expect(member.page).toHaveURL("/cartera");

    // Cada cambio queda en «Cambios recientes».
    await settle(page);
    await page.goto("/admin/cuentas");
    await expect(page.getByText(`${ADMIN} cambió el rol de ${member.email}: Autónomo → Gestor`)).toBeVisible();
    await expect(page.getByText(`${ADMIN} suspendió la cuenta de ${member.email}`)).toBeVisible();
    await expect(page.getByText(`${ADMIN} reactivó la cuenta de ${member.email}`)).toBeVisible();
  });
});

// --- Documentos (sin publicar: solo borradores) ---------------------------------------------------------------------------------

test.describe("documentos · borradores", () => {
  test.setTimeout(120_000);

  test("AC-12, AC-13, AC-25 · la lista, los errores de todos los campos a la vez, crear, guardar, confirmar y descartar", async ({ pageAs, kb }) => {
    const page = await pageAs("adan");
    const dialogs = watchDialogs(page);

    // La lista: las tres pestañas, el aviso y el indicador de sincronización.
    await page.goto("/admin/conocimiento");
    await expect(page.getByRole("heading", { level: 1, name: "Base de conocimiento" })).toBeVisible();
    await expect(page.getByRole("navigation", { name: "Estados de los documentos" }).getByRole("link")).toHaveText(["Publicados", "Borradores", "Retirados"]);
    await expect(page.getByRole("link", { name: "Publicados" })).toHaveAttribute("aria-current", "page");
    await expect(page.getByText("No pegues datos personales ni de clientes").first()).toBeVisible();
    await expect(sync(page)).toBeVisible();
    await expectNoHorizontalScroll(page);
    await page.getByRole("link", { name: "Borradores" }).click();
    await expect(page).toHaveURL(/estado=draft/);
    await expect(page.getByRole("link", { name: "Borradores" })).toHaveAttribute("aria-current", "page");

    // Nuevo documento: una ayuda de la app no pide organismo ni enlace; una fuente oficial sí.
    await page.goto("/admin/conocimiento/nuevo");
    await expectEveryFieldLabelled(page);
    await expect(page.getByRole("combobox", { name: "Tipo" })).toHaveValue("app_help");
    await expect(page.getByLabel("Organismo")).toHaveCount(0);
    await expect(page.getByLabel("Enlace a la fuente")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Guardar y publicar" }), "un documento nuevo solo se crea").toHaveCount(0);
    await page.getByRole("combobox", { name: "Tipo" }).selectOption("official");
    await expect(page.getByLabel("Organismo")).toBeVisible();
    await expect(page.getByLabel("Enlace a la fuente")).toBeVisible();
    await expectEveryFieldLabelled(page);

    // AC-13: el formulario vacío da todos los errores a la vez, en el resumen (con el foco) y junto a cada campo.
    await page.getByRole("button", { name: "Crear borrador" }).click();
    const summary = page.getByRole("alert").filter({ hasText: "Revisa los campos marcados" });
    await expect(summary).toBeFocused();
    expect(await summary.getByRole("listitem").count(), "un error por campo obligatorio").toBeGreaterThanOrEqual(5);
    for (const name of ["title", "publisher", "url", "valid_as_of", "body"]) await expect(page.locator(`#doc-nuevo-${name}-error`), name).toBeVisible();
    await expect(page.getByLabel("Título")).toHaveAttribute("aria-invalid", "true");
    await expectNoHorizontalScroll(page);

    // Datos concretos no válidos: título de 201 caracteres, http:// y vigencia futura. Se espera a que la acción termine antes de teclear (React repone el formulario).
    await expect(page.getByRole("button", { name: "Crear borrador" })).toBeEnabled();
    await settle(page);
    await page.getByLabel("Título").fill("x".repeat(201));
    await page.getByLabel("Organismo").fill("AEAT");
    await page.getByLabel("Enlace a la fuente").fill("http://www.boe.es/ley");
    await page.getByLabel("Vigencia").fill("2999-01-01");
    await page.getByLabel("Texto", { exact: true }).fill(BODY);
    await page.getByRole("button", { name: "Crear borrador" }).click();
    await expect(page.locator("#doc-nuevo-title-error")).toBeVisible();
    await expect(page.locator("#doc-nuevo-url-error")).toBeVisible();
    await expect(page.locator("#doc-nuevo-valid_as_of-error")).toBeVisible();
    await expect(page.locator("#doc-nuevo-publisher-error")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Crear borrador" })).toBeEnabled();
    await settle(page);
    await expect(page.getByLabel("Título"), "lo escrito se conserva tras los errores").toHaveValue("x".repeat(201));
    await expect(page.getByLabel("Texto", { exact: true })).toHaveValue(BODY);

    // AC-12: con datos buenos se crea el borrador, y el texto de varias líneas con tabulador vuelve idéntico (CRLF → LF).
    const official = kb.title("oficial");
    await page.getByLabel("Título").fill(official);
    await page.getByLabel("Enlace a la fuente").fill("https://www.boe.es/buscar/act.php?id=BOE-A-1992-28740");
    await page.getByLabel("Vigencia").fill("2026-10-01");
    await page.getByRole("button", { name: "Crear borrador" }).click();
    await expect(page).toHaveURL(/\/admin\/conocimiento\/[0-9a-f-]{36}\?aviso=creado/);
    await expect(page.getByRole("heading", { level: 1, name: official })).toBeVisible();
    await expect(notice(page)).toHaveText("Borrador creado.");
    await expect(field(page, "Texto")).toHaveValue(BODY);
    await expectNoHorizontalScroll(page);
    await expectEveryFieldLabelled(page);
    const draftUrl = page.url().split("?")[0]!;

    // Guardar el borrador.
    await field(page, "Texto").fill(`${BODY}\nQuinta línea`);
    await page.getByRole("button", { name: "Guardar borrador" }).click();
    await expect(page.getByText("Borrador guardado.")).toBeVisible();
    await expect(field(page, "Texto")).toHaveValue(`${BODY}\nQuinta línea`);

    // «Guardar y publicar» pide confirmación: el foco, Escape y Cancelar.
    const publish = page.getByRole("button", { name: "Guardar y publicar" });
    await publish.click();
    const sure = page.getByRole("button", { name: "Sí, guardar y publicar" });
    await expect(sure, "el foco empieza en «Confirmar»").toBeFocused();
    await page.keyboard.press("Escape");
    await expect(publish, "Escape devuelve el foco al botón de origen").toBeFocused();
    await publish.click();
    await page.getByRole("button", { name: "Cancelar" }).click();
    await expect(publish, "Cancelar devuelve el foco al botón de origen").toBeFocused();
    await expectNoHorizontalScroll(page);

    // Con errores, «Guardar y publicar» no publica nada: el servidor rechaza el guardado antes y el borrador sigue siendo un borrador.
    await field(page, "Título").fill("");
    await publish.click();
    await sure.click();
    await expect(page.locator("#doc-title-error")).toBeVisible();
    expect(page.url().split("?")[0], "sigue en el borrador").toBe(draftUrl);
    await expect(page.getByRole("button", { name: "Guardar y publicar" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Retirar" })).toHaveCount(0);

    // AC-12 (ayuda de la app): se crea sin organismo ni enlace. Se navega de nuevo (carga completa) para no tener dos pantallas del formulario en el DOM.
    await settle(page);
    await page.goto("/admin/conocimiento/nuevo");
    const help = kb.title("ayuda");
    await page.getByLabel("Título").fill(help);
    await page.getByLabel("Texto", { exact: true }).fill("Cómo se emite una factura, paso a paso.");
    await page.getByRole("button", { name: "Crear borrador" }).click();
    await expect(page).toHaveURL(/\?aviso=creado/);
    await expect(page.getByRole("heading", { level: 1, name: help })).toBeVisible();

    // Descartar pide confirmación; el borrador desaparece y su dirección ya no existe.
    await settle(page);
    await page.goto(draftUrl);
    const discard = page.getByRole("button", { name: "Descartar borrador" });
    await discard.click();
    await expect(page.getByRole("button", { name: "Sí, descartar" }), "descartar lleva el foco en «Confirmar»").toBeFocused();
    await page.keyboard.press("Escape");
    await expect(discard).toBeFocused();
    await discard.click();
    await page.getByRole("button", { name: "Sí, descartar" }).click();
    await expect(page).toHaveURL(/estado=draft&aviso=descartado/);
    await expect(notice(page)).toHaveText("Borrador descartado.");
    await settle(page);
    await page.goto(draftUrl);
    await expect(page.getByRole("heading", { name: "No encontramos ese documento" })).toBeVisible();

    expect(dialogs, "diálogos del navegador").toEqual([]);
  });
});

// --- Documentos (publicar, nueva versión y retirar con el agente) -------------------------------------------------------------

test.describe("documentos · publicar", () => {
  test.setTimeout(300_000);

  test("AC-14 a AC-17, AC-19 · publicar con el agente que acepta, texto plano, nueva versión que retira la anterior y retirar", async ({ pageAs, kbExclusive: kb }, testInfo) => {
    test.skip(!desktopOnly(testInfo.project.name), "publicar se comprueba a 1.440 px: a 390 px la maquetación ya la cubre la prueba de borradores");
    const page = await pageAs("adan");
    const title = kb.title("publicado");
    const draft = await kb.api.createDraft({
      kind: "official",
      title,
      publisher: "AEAT",
      url: "https://www.boe.es/buscar/act.php?id=BOE-A-1992-28740",
      valid_as_of: "2026-10-01",
      body: BODY,
    });

    // AC-14, AC-19: publicar guarda y publica; el agente acepta y queda «Sincronizado».
    await page.goto(`/admin/conocimiento/${draft.id}`);
    await page.getByRole("button", { name: "Guardar y publicar" }).click();
    await page.getByRole("button", { name: "Sí, guardar y publicar" }).click();
    await expect(page).toHaveURL(/\?aviso=publicado$/);
    await expect(notice(page)).toHaveText("Documento publicado. El asistente ya tiene la última versión.");
    await expect(sync(page)).toContainText("Sincronizado");

    // AC-15: lo publicado no se edita y su texto es texto plano, exactamente el guardado.
    await expect(page.getByRole("button", { name: "Guardar borrador" })).toHaveCount(0);
    expect(await page.locator("pre").innerText(), "el texto publicado es exactamente el guardado").toBe(BODY);
    await expect(page.locator("pre").locator("b, script")).toHaveCount(0);
    expect(await page.evaluate(() => (window as unknown as { __xss?: number }).__xss), "el <script> del texto no se ejecuta").toBeUndefined();
    const source = page.getByRole("link", { name: /boe\.es/ });
    await expect(source).toHaveAttribute("rel", "noopener noreferrer");
    await expect(source).toHaveAttribute("target", "_blank");
    await expectNoHorizontalScroll(page);
    const v1 = page.url().split("?")[0]!;

    // AC-16: nueva versión → borrador v2; una segunda «Nueva versión» con un borrador abierto la rechaza el servidor.
    await page.getByRole("button", { name: "Nueva versión" }).click();
    await expect(page).toHaveURL(/\?aviso=version/);
    await expect(notice(page)).toContainText("Nueva versión creada");
    await expect(page.getByText(/^Versión 2$/).locator("visible=true")).toBeVisible();
    const v2 = page.url().split("?")[0]!;
    await settle(page);
    await page.goto(v1);
    await page.getByRole("button", { name: "Nueva versión" }).click();
    await expect(page.getByText("Esa acción no se puede hacer con el documento en su estado actual.")).toBeVisible();
    await expect(page).toHaveURL(v1);

    // Publicar la v2 retira la v1: sale de «Publicados» y aparece en «Retirados».
    await settle(page);
    await page.goto(v2);
    await field(page, "Título").fill(`${title} v2`);
    await page.getByRole("button", { name: "Guardar y publicar" }).click();
    await page.getByRole("button", { name: "Sí, guardar y publicar" }).click();
    await expect(page).toHaveURL(/\?aviso=publicado$/);
    await settle(page);
    await page.goto("/admin/conocimiento");
    await expect(page.getByRole("link", { name: `${title} v2`, exact: true }).locator("visible=true")).toBeVisible();
    await expect(page.getByRole("link", { name: title, exact: true })).toHaveCount(0);
    await settle(page);
    await page.goto("/admin/conocimiento?estado=retired");
    await expect(page.getByRole("link", { name: title, exact: true }).locator("visible=true")).toBeVisible();
    await expectNoHorizontalScroll(page);

    // AC-17: retirar pide confirmación (foco, Escape) y deja solo «Nueva versión».
    await settle(page);
    await page.goto(v2);
    const retire = page.getByRole("button", { name: "Retirar" });
    await retire.click();
    await expect(page.getByRole("button", { name: "Sí, retirar" }), "retirar lleva el foco en «Confirmar»").toBeFocused();
    await page.keyboard.press("Escape");
    await expect(retire).toBeFocused();
    await retire.click();
    await page.getByRole("button", { name: "Sí, retirar" }).click();
    await expect(page).toHaveURL(/\?aviso=retirado$/);
    await expect(notice(page)).toHaveText("Documento retirado. El asistente ya no lo consulta.");
    await expect(page.getByRole("button", { name: "Retirar" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Nueva versión" })).toBeVisible();
  });
});

// --- Documentos (el agente falla y se recupera) -------------------------------------------------------------------------------

test.describe("documentos · el agente falla", () => {
  test.setTimeout(300_000);

  const CASES = [
    { marker: "unavailable", reason: "el asistente no ha respondido" },
    { marker: "rejected", reason: "el asistente ha rechazado la base de conocimiento" },
    { marker: "invalid_ack", reason: "el asistente ha respondido algo que no esperábamos" },
  ] as const;

  for (const { marker, reason } of CASES) {
    test(`AC-20, AC-21 · [[kb:${marker}]]: la publicación se mantiene, queda «Pendiente de sincronizar» y «Reintentar» recupera al agente`, async ({ pageAs, kbExclusive: kb }, testInfo) => {
      test.skip(!desktopOnly(testInfo.project.name), "se comprueba a 1.440 px");
      const page = await pageAs("adan");
      const draft = await kb.api.createDraft({ kind: "app_help", title: kb.title(marker), body: `Texto de la prueba [[kb:${marker};times=1]]` });

      await page.goto(`/admin/conocimiento/${draft.id}`);
      await page.getByRole("button", { name: "Guardar y publicar" }).click();
      await page.getByRole("button", { name: "Sí, guardar y publicar" }).click();
      await expect(page).toHaveURL(/\?aviso=publicado-pendiente$/);
      await expect(notice(page)).toContainText("El asistente todavía no tiene la última versión");
      await expect(page.getByRole("button", { name: "Retirar" }), "la publicación se mantiene").toBeVisible();
      await expect(sync(page)).toContainText("Pendiente de sincronizar");
      await expect(sync(page)).toContainText(reason);

      await sync(page).getByRole("button", { name: "Reintentar" }).click();
      await expect(sync(page)).toContainText("Sincronizado");
      await expect(sync(page).getByText("Sincronizado con el asistente.")).toBeVisible();
      await expect(sync(page).locator("p[tabindex='-1']"), "el foco pasa al estado al desaparecer el botón").toBeFocused();
      await expect(sync(page).getByRole("button", { name: "Reintentar" })).toHaveCount(0);
    });
  }

  test("AC-20 · retirar con el agente caído mantiene la retirada y avisa; al salir el documento que lo rompe, vuelve a sincronizar", async ({ pageAs, kbExclusive: kb }, testInfo) => {
    test.skip(!desktopOnly(testInfo.project.name), "se comprueba a 1.440 px");
    const page = await pageAs("adan");
    const fine = await kb.api.createDraft({ kind: "app_help", title: kb.title("sano"), body: "Texto que el agente acepta" });
    const broken = await kb.api.createDraft({ kind: "app_help", title: kb.title("roto"), body: "Texto [[kb:unavailable]]" }); // sin `times`: falla siempre mientras esté publicado

    for (const [draft, url] of [
      [fine, /\?aviso=publicado$/],
      [broken, /\?aviso=publicado-pendiente$/],
    ] as const) {
      await settle(page);
      await page.goto(`/admin/conocimiento/${draft.id}`);
      await page.getByRole("button", { name: "Guardar y publicar" }).click();
      await page.getByRole("button", { name: "Sí, guardar y publicar" }).click();
      await expect(page).toHaveURL(url);
    }

    // Retirar el sano con el roto aún publicado: la retirada se mantiene y el asistente no se entera.
    await settle(page);
    await page.goto(`/admin/conocimiento/${fine.id}`);
    await page.getByRole("button", { name: "Retirar" }).click();
    await page.getByRole("button", { name: "Sí, retirar" }).click();
    await expect(page).toHaveURL(/\?aviso=retirado-pendiente$/);
    await expect(notice(page)).toContainText("El asistente todavía no lo sabe");
    await expect(sync(page)).toContainText("Pendiente de sincronizar");

    // Retirar el roto: la instantánea ya no lo lleva y el agente vuelve a aceptar.
    await settle(page);
    await page.goto(`/admin/conocimiento/${broken.id}`);
    await page.getByRole("button", { name: "Retirar" }).click();
    await page.getByRole("button", { name: "Sí, retirar" }).click();
    await expect(page).toHaveURL(/\?aviso=retirado$/);
    await expect(sync(page)).toContainText("Sincronizado");
  });
});

// --- Permisos ---------------------------------------------------------------------------------------------------------------------

const ADMIN_ROUTES = ["/admin/cuentas", "/admin/conocimiento", "/admin/conocimiento/nuevo", "/admin/conocimiento/3f2a9c1e-5b7d-4e8a-9c3b-1a2b3c4d5e6f"];

for (const role of ["alicia", "gina"] as const) {
  test(`AC-04, AC-25 · ${role} no ve la administración en el menú y sus pantallas la llevan a /403`, async ({ pageAs }) => {
    const page = await pageAs(role);
    await page.goto(PEOPLE[role].home);
    const nav = page.getByRole("navigation", { name: "Apartados" });
    await expect(nav.getByText("Cuentas", { exact: true })).toHaveCount(0);
    await expect(nav.getByText("Base de conocimiento", { exact: true })).toHaveCount(0);
    for (const target of ADMIN_ROUTES) {
      await settle(page);
      await page.goto(target);
      await expect(page, target).toHaveURL("/403");
      await expect(page.getByRole("heading", { level: 1 })).toHaveText("No tienes acceso a esta sección");
    }
  });
}

test("AC-04 · sin sesión, la administración lleva a /login con la dirección a la que volver", async ({ page }) => {
  for (const target of ["/admin/cuentas", "/admin/conocimiento", "/admin/conocimiento/nuevo"]) {
    await page.goto(target);
    await expect(page, target).toHaveURL(new RegExp(`/login\\?next=(${encodeURIComponent(target)}|${target})`));
  }
});

test("AC-25 · un documento que no existe, o cuya dirección no es un id, da «No encontramos ese documento»", async ({ pageAs }) => {
  const page = await pageAs("adan");
  for (const id of ["a1000000-0000-4000-8000-0000000000ff", "abc", "..%2Fcuentas"]) {
    await settle(page);
    await page.goto(`/admin/conocimiento/${id}`);
    await expect(page.getByRole("heading", { level: 1, name: "No encontramos ese documento" }), id).toBeVisible();
  }
});
