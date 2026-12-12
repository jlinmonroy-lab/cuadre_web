// SPEC-W-016 AC-08 (D-06) · Los anchos intermedios: 768, 900, 901, 1.280 y 1.439 px, solo en Chromium (el desbordamiento no depende del motor).
// En cada ancho, sin scroll horizontal y con la barra en su sitio: superior hasta 900 px y lateral desde 901. Las de 390 y 1.440 ya las mira
// `responsive.spec.ts` en los seis proyectos.
import { randomUUID } from "node:crypto";

import type { Page, TestInfo } from "@playwright/test";

import { expect, test } from "./helpers/fixtures";
import { madridToday } from "./helpers/invoices";
import { expectNoHorizontalScroll } from "./helpers/layout";
import { ANONYMOUS_PAGES, expectShellInPlace, SIGNED_IN_PAGES } from "./helpers/pages";

const WIDTHS = [768, 900, 901, 1280, 1439] as const;
const HEIGHT = 900;

function onlyChromium(testInfo: TestInfo): void {
  test.skip(testInfo.project.name !== "chromium-1440", "El barrido de anchos se hace una vez, en Chromium (SPEC-W-016 D-06).");
}

/** Recorre los anchos sobre la página ya abierta, recargándola en cada uno para que la maquetación sea la de ese ancho desde el principio. */
async function sweep(page: Page, signedIn: boolean): Promise<void> {
  for (const width of WIDTHS) {
    await page.setViewportSize({ width, height: HEIGHT });
    await page.reload();
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expectNoHorizontalScroll(page);
    if (signedIn) await expectShellInPlace(page, width);
  }
}

for (const path of ANONYMOUS_PAGES) {
  test(`anchos · ${path} sin sesión, de 768 a 1.439 px`, async ({ page }, testInfo) => {
    onlyChromium(testInfo);
    await page.goto(path);
    await sweep(page, false);
  });
}

for (const [role, path] of SIGNED_IN_PAGES) {
  test(`anchos · ${path} como ${role}, de 768 a 1.439 px`, async ({ pageAs }, testInfo) => {
    onlyChromium(testInfo);
    const page = await pageAs(role);
    await page.goto(path);
    await sweep(page, true);
  });
}

test("anchos · el detalle de una factura y de un gasto, y Gastos con datos (tarjetas y tabla a 1.280 px), de 768 a 1.439 px", async ({ gastosPage: page, biller, ledger }, testInfo) => {
  onlyChromium(testInfo);
  const issued = await biller.invoices.issue({ client_id: biller.clients.euBusiness.id, concept: `Anchos ${randomUUID().slice(0, 8)}`, base_cents: 98_765 });
  const expense = await ledger.create(`Gasto con un concepto bastante largo para probar los anchos ${randomUUID().slice(0, 8)}`, madridToday(), 12_345);

  for (const path of [`/facturas/${issued.id}`, `/gastos/registrados/${expense.id}`, "/gastos", "/facturas"]) {
    await page.goto(path);
    await sweep(page, true);
  }
});
