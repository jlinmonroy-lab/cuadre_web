// SPEC-W-016 · Los tres flujos clave del charter de principio a fin (AC-01 a AC-03, D-04), en los seis proyectos (Chromium, Firefox y WebKit;
// 390 y 1.440 px): emitir factura, subir gasto y ver trimestre. En cada paso, sin scroll horizontal, con todos los campos etiquetados y axe limpio.
// AC-04 (D-05): los mismos tres flujos solo con teclado, en Chromium a 1.440 px. AC-11: con `prefers-reduced-motion`, los indicadores no giran.
//
// La cuenta es la del worker (`gastosPage`): las facturas emitidas se quedan (RES-03) y los gastos se anulan al empezar y al terminar (`ledger`).
import { randomUUID } from "node:crypto";

import type { Locator, Page, TestInfo } from "@playwright/test";

import { expectNoAxeViolations } from "./helpers/a11y";
import { pngFile, uniqueName, type UploadFile } from "./helpers/files";
import { expect, settle, test } from "./helpers/fixtures";
import { DOCUMENT_URL, READING_TIMEOUT, READY, registerButton, shown, uploadRow } from "./helpers/gastos";
import { expectEveryFieldLabelled, expectNoHorizontalScroll } from "./helpers/layout";

const INVOICE_URL = /\/facturas\/[0-9a-f-]{36}\?emitida=1$/;
const SUPPLIER = "Nubesoft S.L."; // el proveedor del ejemplo `invoice_ok` del contrato

/** Lo que se exige en cada paso de un flujo (AC-01 a AC-03). */
async function checkStep(page: Page, label: string): Promise<void> {
  // Tras una navegación del cliente, Next.js pone el `<title>` al terminar: se espera a que esté antes de medir (axe exige título).
  await expect(page).toHaveTitle(/\S/);
  await expectNoHorizontalScroll(page);
  await expectEveryFieldLabelled(page);
  await expectNoAxeViolations(page, { label });
}

const concept = (testInfo: TestInfo): string => `Flujo ${testInfo.project.name} ${randomUUID().slice(0, 8)}`;
const invoiceField = (page: Page, name: string): Locator => shown(page.locator(`#factura-nueva-${name}`));
const issueButton = (page: Page): Locator => shown(page.getByRole("button", { name: "Emitir factura" }));
const newInvoiceSummary = (page: Page): Locator => shown(page.locator("summary", { hasText: "Nueva factura" }));
const sheet = (page: Page, model: "303" | "130"): Locator => shown(page.locator(`section[aria-labelledby='modelo-${model}']`));
const boxDetails = (page: Page, code: string): Locator =>
  sheet(page, "303")
    .locator("li")
    .filter({ has: page.locator("span", { hasText: new RegExp(`^Casilla ${code}$`) }) })
    .first()
    .locator("details");
const modelLink = (page: Page, model: "130" | "303"): Locator => page.getByRole("navigation", { name: "Modelo", exact: true }).getByRole("link", { name: new RegExp(model) });

async function open(page: Page, path: string, heading: string): Promise<void> {
  await settle(page); // no se navega con una petición RSC a medias (ver `settle`)
  await page.goto(path);
  await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
}

/** Espera a que el agente de E2E termine la lectura de `file` en la lista de subidas. */
async function waitRead(page: Page, file: UploadFile): Promise<void> {
  await expect(uploadRow(page, file).getByText(READY)).toBeVisible({ timeout: READING_TIMEOUT });
}

// --- AC-01 a AC-03 · Los tres flujos con ratón, en los seis proyectos -------------------------------------------------------------------------------

test("flujo · emitir factura: formulario, vista previa, emitir y el detalle con su PDF (AC-01)", async ({ gastosPage: page, biller }, testInfo) => {
  await open(page, "/facturas", "Facturas");
  if (!(await invoiceField(page, "concept").isVisible())) await newInvoiceSummary(page).click();
  await invoiceField(page, "client_id").selectOption({ label: biller.clients.national.name });
  await invoiceField(page, "base").fill("1.234,56");
  await invoiceField(page, "concept").fill(concept(testInfo));
  await expect(shown(page.locator("section[aria-labelledby='vista-previa']"))).toContainText("Nacional");
  await checkStep(page, "factura · formulario con vista previa");

  await settle(page); // la vista previa se pide al servidor: no se emite con esa petición a medias (un clic se colgó así una vez en Firefox)
  await issueButton(page).click();
  await expect(page).toHaveURL(INVOICE_URL, { timeout: 30_000 });
  await expect(page.getByRole("heading", { level: 1 })).toContainText(/^Factura \d{4}-\d+$/);
  const pdf = shown(page.getByRole("link", { name: "Descargar PDF" }));
  await expect(pdf).toHaveAttribute("href", /\/facturas\/[0-9a-f-]{36}\/pdf$/);
  const response = await page.request.get((await pdf.getAttribute("href"))!);
  expect(response.status()).toBe(200);
  expect((await response.body()).subarray(0, 5).toString("latin1"), "no es un PDF").toBe("%PDF-");
  await checkStep(page, "factura · detalle emitida");
});

test("flujo · subir gasto: «Hacer una foto», lectura, revisión y registro (AC-02, US-011)", async ({ gastosPage: page, ledger }) => {
  await ledger.voidAll(); // «No está registrada ya» no debe chocar con un gasto de otra prueba
  await open(page, "/gastos", "Gastos");
  const camera = page.locator("#gastos-camara");
  await expect(camera, "el campo de foto abre la cámara en el móvil").toHaveAttribute("capture", "environment");
  await expect(camera).toHaveAttribute("accept", "image/*");
  await checkStep(page, "gasto · Gastos antes de subir");

  const file = pngFile(uniqueName("flujo-foto", "png"), "fixture:invoice_ok");
  await camera.setInputFiles(file);
  await waitRead(page, file);
  await uploadRow(page, file).getByRole("link", { name: /^(Revisar|Abrir)$/ }).click();
  await expect(page).toHaveURL(DOCUMENT_URL);
  await expect(registerButton(page)).toBeEnabled({ timeout: READING_TIMEOUT });
  await settle(page); // la revisión se refresca sola mientras se lee: se mide con la pantalla quieta
  await checkStep(page, "gasto · revisión");

  await registerButton(page).click();
  await expect(page).toHaveURL(/\/gastos\?aviso=registrado$/);
  await expect(shown(page.getByRole("region", { name: "Gastos registrados" }).locator("tbody tr, article")).filter({ hasText: SUPPLIER }).first()).toBeVisible();
  await checkStep(page, "gasto · lista con el gasto registrado");
});

test("flujo · ver trimestre: el 303 con los documentos de la casilla 07 y el 130 (AC-03)", async ({ gastosPage: page, biller }, testInfo) => {
  await biller.invoices.issue({ client_id: biller.clients.national.id, concept: concept(testInfo), base_cents: 54_321 });
  await open(page, "/trimestres", "Trimestres");
  await expect(sheet(page, "303")).toBeVisible();
  const details = boxDetails(page, "07");
  await details.locator("summary").click();
  await expect(details).toHaveAttribute("open", "");
  await expect(details.getByRole("link").first()).toBeVisible();
  await checkStep(page, "trimestre · 303 con la casilla 07 abierta");

  await modelLink(page, "130").click();
  await expect(page).toHaveURL(/\/trimestres\?.*model=130/);
  await expect(sheet(page, "130")).toBeVisible();
  await checkStep(page, "trimestre · 130");
});

// --- AC-04 · Solo teclado (Chromium a 1.440 px, D-05) ----------------------------------------------------------------------------------------------

function keyboardOnly(testInfo: TestInfo): void {
  test.skip(testInfo.project.name !== "chromium-1440", "El teclado se recorre en Chromium a 1.440 px (SPEC-W-016 D-05); el resto lo cubre axe.");
}

/** Firma del estilo que cambia con el foco (como en `responsive.spec.ts`). */
const focusSignature = (locator: Locator): Promise<string> =>
  locator.evaluate((el) => {
    const style = getComputedStyle(el);
    return [style.boxShadow, style.outlineStyle, style.outlineWidth, style.outlineColor, style.borderColor].join("|");
  });

type FocusPath = { last: { x: number; y: number } | null };

/**
 * Pulsa Tab hasta que `target` tiene el foco (como mucho 150 veces), comprueba que el foco se ve en `visible` (el mismo elemento o, para un `input`
 * oculto, su etiqueta-botón) y que el orden sigue el visual: cada control del recorrido está más abajo que el anterior, o en la misma fila y a su derecha.
 */
async function tabTo(page: Page, target: Locator, path: FocusPath, visible: Locator = target): Promise<void> {
  const resting = await focusSignature(visible);
  for (let presses = 0; presses < 150; presses++) {
    if (await target.evaluate((el) => el === document.activeElement)) break;
    await page.keyboard.press("Tab");
  }
  await expect(target).toBeFocused();
  expect(await focusSignature(visible), "el control con el foco debe verse distinto").not.toBe(resting);
  const box = (await visible.boundingBox())!;
  if (path.last) {
    const sameRow = Math.abs(box.y - path.last.y) <= 4;
    expect(box.y > path.last.y + 4 || (sameRow && box.x > path.last.x), "el foco sigue el orden visual").toBe(true);
  }
  path.last = { x: box.x, y: box.y };
}

/** Coloca el foco al principio del documento (antes del enlace de salto). */
async function startFromTop(page: Page): Promise<FocusPath> {
  await page.locator("body").evaluate((body) => {
    (document.activeElement as HTMLElement | null)?.blur();
    body.focus();
  });
  return { last: null };
}

test("teclado · emitir factura sin ratón (AC-04)", async ({ gastosPage: page, biller }, testInfo) => {
  keyboardOnly(testInfo);
  await open(page, "/facturas", "Facturas");
  let path = await startFromTop(page);
  if (!(await invoiceField(page, "concept").isVisible())) {
    await tabTo(page, newInvoiceSummary(page), path);
    await page.keyboard.press("Enter");
    await expect(invoiceField(page, "concept")).toBeVisible();
  }
  path = { last: null }; // el orden se mide dentro del formulario
  const client = invoiceField(page, "client_id");
  await tabTo(page, client, path);
  for (let step = 0; step < 20 && (await client.locator("option:checked").innerText()) !== biller.clients.national.name; step++) {
    await page.keyboard.press("ArrowDown");
  }
  await expect(client.locator("option:checked")).toHaveText(biller.clients.national.name);
  await tabTo(page, invoiceField(page, "base"), path);
  await page.keyboard.type("987,65");
  await tabTo(page, invoiceField(page, "concept"), path);
  await page.keyboard.type(concept(testInfo));
  await tabTo(page, issueButton(page), path);
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(INVOICE_URL, { timeout: 30_000 });
  await expect(page.getByRole("heading", { level: 1 })).toContainText(/^Factura \d{4}-\d+$/);
});

test("teclado · subir y registrar un gasto sin ratón (AC-04)", async ({ gastosPage: page, ledger }, testInfo) => {
  keyboardOnly(testInfo);
  await ledger.voidAll();
  await open(page, "/gastos", "Gastos");
  const path = await startFromTop(page);
  const file = pngFile(uniqueName("flujo-teclado", "png"), "fixture:invoice_ok");
  await tabTo(page, page.locator("#gastos-camara"), path, page.locator("label[for='gastos-camara']"));
  const [chooser] = await Promise.all([page.waitForEvent("filechooser"), page.keyboard.press("Enter")]);
  await chooser.setFiles(file);
  await waitRead(page, file);

  await tabTo(page, uploadRow(page, file).getByRole("link", { name: /^(Revisar|Abrir)$/ }), { last: null });
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(DOCUMENT_URL);
  await expect(registerButton(page)).toBeEnabled({ timeout: READING_TIMEOUT });
  await tabTo(page, registerButton(page), await startFromTop(page));
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/gastos\?aviso=registrado$/);
});

test("teclado · ver trimestre sin ratón: abrir una casilla y pasar al 130 (AC-04)", async ({ gastosPage: page, biller }, testInfo) => {
  keyboardOnly(testInfo);
  await biller.invoices.issue({ client_id: biller.clients.national.id, concept: concept(testInfo), base_cents: 45_678 });
  await open(page, "/trimestres", "Trimestres");
  const path = await startFromTop(page);
  await tabTo(page, modelLink(page, "130"), path);
  const details = boxDetails(page, "07");
  await tabTo(page, details.locator("summary"), path);
  await page.keyboard.press("Enter");
  await expect(details).toHaveAttribute("open", "");

  await tabTo(page, modelLink(page, "130"), await startFromTop(page));
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/trimestres\?.*model=130/);
  await expect(sheet(page, "130")).toBeVisible();
});

// --- AC-11 · Movimiento reducido (Chromium) -------------------------------------------------------------------------------------------------------

test("movimiento reducido · con prefers-reduced-motion los indicadores no giran; sin él, sí (AC-11)", async ({ gastosPage: page }, testInfo) => {
  test.skip(!testInfo.project.name.startsWith("chromium"), "Se mide en Chromium: la regla es CSS y no depende del motor.");
  const seconds = (locator: Locator): Promise<number> =>
    locator.evaluate((el) => {
      const value = getComputedStyle(el).animationDuration.split(",")[0]!.trim();
      return value.endsWith("ms") ? Number.parseFloat(value) / 1000 : Number.parseFloat(value);
    });

  await page.emulateMedia({ reducedMotion: "no-preference" });
  await open(page, "/gastos", "Gastos");
  const file = pngFile(uniqueName("flujo-movimiento", "png"), "fixture:invoice_ok;delay=6000");
  await page.locator("#gastos-archivos").setInputFiles(file);
  const spinner = uploadRow(page, file).locator(".animate-spin").first();
  await expect(spinner).toBeVisible();
  expect(await seconds(spinner), "sin preferencia, el indicador gira (control de la prueba)").toBeGreaterThan(0.1);

  await page.emulateMedia({ reducedMotion: "reduce" });
  expect(await seconds(spinner), "con movimiento reducido, ninguna animación dura más de 0,01 s").toBeLessThanOrEqual(0.01);
  await waitRead(page, file);
});
