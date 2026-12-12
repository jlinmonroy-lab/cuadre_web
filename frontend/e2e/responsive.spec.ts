// AC-14 · Interfaz adaptable y accesible, en los seis proyectos (Chromium, Firefox y WebKit; 390 y 1.440 px).
// SPEC-W-016 AC-05: además, axe-core (WCAG 2.1 A y AA) en cada página, sin infracciones (helpers/a11y.ts).
// SPEC-W-016 AC-06 y AC-07: también `/restablecer` y las páginas de detalle, y las etiquetas en las páginas con sesión.
import { randomUUID } from "node:crypto";

import type { Page } from "@playwright/test";

import { expectNoAxeViolations } from "./helpers/a11y";
import { AdminApi } from "./helpers/admin";
import { API_URL, PEOPLE } from "./helpers/env";
import { pngFile, uniqueName } from "./helpers/files";
import { expect, settle, test } from "./helpers/fixtures";
import { READING_TIMEOUT, text, uploadAndOpen } from "./helpers/gastos";
import { madridToday } from "./helpers/invoices";
import { expectEveryFieldLabelled, expectNoHorizontalScroll } from "./helpers/layout";
import { waitForLink } from "./helpers/mailpit";
import { ANONYMOUS_PAGES, expectShellInPlace, NAV_BREAKPOINT, SIGNED_IN_PAGES } from "./helpers/pages";
import { signUpAndConfirm, uniqueEmail } from "./helpers/session";

for (const path of ANONYMOUS_PAGES) {
  test(`responsive · ${path} sin sesión: sin scroll horizontal y con todos los campos etiquetados`, async ({ page }) => {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expectNoHorizontalScroll(page);
    await expectEveryFieldLabelled(page);
    await expectNoAxeViolations(page);
  });
}

for (const [role, path] of SIGNED_IN_PAGES) {
  test(`responsive · ${path} como ${role}: sin scroll horizontal, con la barra en su sitio y todos los campos etiquetados`, async ({ pageAs }, testInfo) => {
    const page = await pageAs(role);
    await page.goto(path);
    await expectPageReady(page, testInfo.project.use.viewport!.width);
  });
}

/** Lo que se exige a cada página con sesión: título, sin scroll horizontal, la barra en su sitio, etiquetas (SPEC-W-016 AC-07) y axe (AC-05). */
async function expectPageReady(page: Page, width: number): Promise<void> {
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expectNoHorizontalScroll(page);
  await expectShellInPlace(page, width);
  await expectEveryFieldLabelled(page);
  await expectNoAxeViolations(page);
}

// --- SPEC-W-016 AC-06 · Las páginas que faltaban, con datos sembrados en cada prueba ------------------------------------------------------------

test("responsive · /facturas/[id]: el detalle de una factura emitida", async ({ gastosPage: page, biller }, testInfo) => {
  const issued = await biller.invoices.issue({ client_id: biller.clients.national.id, concept: `Detalle ${randomUUID().slice(0, 8)}`, base_cents: 12_345 });
  await page.goto(`/facturas/${issued.id}`);
  await expect(page.getByRole("heading", { level: 1, name: new RegExp(issued.display_number) })).toBeVisible();
  await expectPageReady(page, testInfo.project.use.viewport!.width);
});

test("responsive · /gastos/registrados/[id]: el detalle de un gasto registrado", async ({ gastosPage: page, ledger }, testInfo) => {
  const concept = `Gasto de detalle ${randomUUID().slice(0, 8)}`;
  const expense = await ledger.create(concept, madridToday(), 4_321);
  await page.goto(`/gastos/registrados/${expense.id}`);
  await expect(page.getByRole("heading", { level: 1, name: concept })).toBeVisible();
  await expectPageReady(page, testInfo.project.use.viewport!.width);
});

test("responsive · /gastos/[id]: la revisión de un documento leído", async ({ gastosPage: page }, testInfo) => {
  await uploadAndOpen(page, pngFile(uniqueName("detalle-revision", "png"), "fixture:invoice_ok"));
  await expect(text(page, "Lectura completa")).toBeVisible({ timeout: READING_TIMEOUT });
  await expectPageReady(page, testInfo.project.use.viewport!.width);
});

test("responsive · /cartera/[ownerId] y su factura: la ficha que ve el gestor", async ({ pageAs, gastosUser, biller, gestor }, testInfo) => {
  const issued = await biller.invoices.issue({ client_id: biller.clients.national.id, concept: `Ficha ${randomUUID().slice(0, 8)}`, base_cents: 23_456 });
  await gestor.owner.invite(PEOPLE.gina.email);
  const ownerId = await gestor.gina.acceptFrom(gastosUser.name);
  const gina = await pageAs("gina");
  const width = testInfo.project.use.viewport!.width;

  await gina.goto(`/cartera/${ownerId}`);
  await expect(gina.getByRole("heading", { level: 1, name: gastosUser.name })).toBeVisible();
  await expectPageReady(gina, width);

  await gina.goto(`/cartera/${ownerId}/facturas/${issued.id}`);
  await expect(gina.getByRole("heading", { level: 1, name: new RegExp(issued.display_number) })).toBeVisible();
  await expectPageReady(gina, width);
  await settle(gina);
});

test("responsive · /admin/conocimiento/[id]: un borrador de la base de conocimiento", async ({ pageAs, request }, testInfo) => {
  const tag = `E2E-W016-${randomUUID().slice(0, 8)}`;
  const admin = new AdminApi(request, API_URL);
  try {
    const draft = await admin.createDraft({ kind: "app_help", title: `${tag} borrador de detalle`, body: "Texto sintético de prueba." });
    const page = await pageAs("adan");
    await page.goto(`/admin/conocimiento/${draft.id}`);
    await expectPageReady(page, testInfo.project.use.viewport!.width);
  } finally {
    await admin.cleanup(tag);
  }
});

test("responsive · /restablecer: con el enlace del correo, el formulario; sin él, la página a la que lleva", async ({ page, browserName }) => {
  await page.goto("/restablecer");
  await expect(page).toHaveURL("/recuperar?aviso=enlace");
  await expectNoHorizontalScroll(page);
  await expectEveryFieldLabelled(page);
  await expectNoAxeViolations(page, { label: "/recuperar?aviso=enlace" });

  const email = uniqueEmail(`${browserName}-w016`);
  await signUpAndConfirm(page, { name: "Restablece E2E", email });
  await page.context().clearCookies();
  await page.goto("/recuperar");
  await page.getByLabel("Correo electrónico").fill(email);
  await page.getByRole("button", { name: "Enviar enlace" }).click();
  await expect(page.getByRole("status")).toBeVisible();
  await page.goto((await waitForLink(email, "recovery")).toString());
  await expect(page).toHaveURL("/restablecer");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Elige una contraseña nueva");
  await expectNoHorizontalScroll(page);
  await expectEveryFieldLabelled(page);
  await expectNoAxeViolations(page);
});

test("responsive · la navegación del autónomo se desplaza dentro de la barra a 390 px y va en columna a 1.440 px", async ({ pageAs }, testInfo) => {
  const page = await pageAs("alicia");
  await page.goto(PEOPLE.alicia.home);
  const nav = page.getByRole("navigation", { name: "Apartados" });
  const items = nav.getByRole("listitem");
  await expect(items).toHaveCount(PEOPLE.alicia.nav.length);

  const overflows = await nav.evaluate((el) => el.scrollWidth > el.clientWidth);
  const first = (await items.nth(0).boundingBox())!;
  const second = (await items.nth(1).boundingBox())!;

  if (testInfo.project.use.viewport!.width < NAV_BREAKPOINT) {
    expect(overflows, "la navegación debe desbordar dentro de su barra, no en la página").toBe(true);
    expect(Math.abs(second.y - first.y), "los apartados van en una fila").toBeLessThan(2);
  } else {
    expect(overflows, "en la barra lateral nada se desplaza").toBe(false);
    expect(second.y, "los apartados van en columna").toBeGreaterThan(first.y);
    expect(Math.abs(second.x - first.x)).toBeLessThan(2);
  }
  await expectNoHorizontalScroll(page);
});

test("responsive · el foco se ve al tabular: el enlace de salto aparece y los campos y el botón cambian de estilo", async ({ page, browserName }) => {
  await page.goto("/login");
  const email = page.getByLabel("Correo electrónico");
  const password = page.getByLabel("Contraseña", { exact: true });
  const submit = page.getByRole("button", { name: "Entrar" });
  const skip = page.getByRole("link", { name: "Saltar al contenido" });

  // Firma del estilo que cambia con el foco, medida en reposo y con el foco puesto (independiente del motor).
  const signature = (locator: import("@playwright/test").Locator) =>
    locator.evaluate((el) => {
      const style = getComputedStyle(el);
      return [style.boxShadow, style.outlineStyle, style.outlineWidth, style.outlineColor, style.borderColor].join("|");
    });
  const resting = { email: await signature(email), password: await signature(password), submit: await signature(submit) };

  // Primer Tab: enlace «Saltar al contenido», oculto hasta recibir el foco. WebKit (como Safari) no detiene el Tab en los enlaces
  // salvo que el usuario lo active (Opción+Tab): allí solo se comprueban los controles de formulario.
  if (browserName === "webkit") {
    test.info().annotations.push({ type: "nota", description: "WebKit no tabula a los enlaces por defecto: no se comprueba el enlace de salto" });
  } else {
    await page.keyboard.press("Tab");
    await expect(skip).toBeFocused();
    expect((await skip.boundingBox())!.width, "el enlace de salto debe hacerse visible con el foco").toBeGreaterThan(40);
  }

  // Se avanza con Tab hasta cada control y se compara su estilo con el de reposo.
  const tabTo = async (target: import("@playwright/test").Locator) => {
    for (let presses = 0; presses < 8; presses++) {
      if (await target.evaluate((el) => el === document.activeElement)) return;
      await page.keyboard.press("Tab");
    }
    await expect(target).toBeFocused();
  };
  await tabTo(email);
  expect(await signature(email), "el campo de correo no muestra el foco").not.toBe(resting.email);
  await tabTo(password);
  expect(await signature(password), "el campo de contraseña no muestra el foco").not.toBe(resting.password);
  await tabTo(submit);
  expect(await signature(submit), "el botón no muestra el foco").not.toBe(resting.submit);
});

// SPEC-W-021 AC-10 · La ventana del asistente: a pantalla completa por debajo de 640 px y de unos 400 px en la esquina desde ahí; sin scroll horizontal.
test("responsive · la ventana del asistente a pantalla completa en el móvil y en la esquina en el ordenador", async ({ pageAs }, testInfo) => {
  const page = await pageAs("alicia");
  await page.goto("/gastos");
  await page.getByRole("button", { name: "Asistente", exact: true }).click();
  const dock = page.getByRole("dialog", { name: "Asistente", exact: true });
  await expect(dock).toBeVisible();
  await expectNoHorizontalScroll(page);
  await expectEveryFieldLabelled(page);
  await expectNoAxeViolations(page, { label: "ventana del asistente" });
  const viewport = testInfo.project.use.viewport!;
  const box = (await dock.boundingBox())!;
  if (viewport.width < 640) {
    expect(Math.round(box.x)).toBe(0);
    expect(Math.round(box.y)).toBe(0);
    expect(Math.round(box.width)).toBe(viewport.width);
    expect(Math.round(box.height)).toBe(viewport.height);
  } else {
    expect(Math.round(box.width)).toBe(400);
    expect(Math.round(viewport.width - (box.x + box.width))).toBe(16); // a 1 rem del borde derecho
    expect(Math.round(viewport.height - (box.y + box.height))).toBe(16); // y del de abajo
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible(); // la página de detrás sigue a la vista
  }
  await expect(dock.getByRole("button", { name: "Minimizar", exact: true })).toBeInViewport();
});
