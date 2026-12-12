// SPEC-W-016 AC-09 (D-01, D-02) · Lighthouse en las pantallas de los flujos clave (§5.3), con el perfil móvil (390 px) y el de escritorio (1.440 px).
// Bloquean accesibilidad ≥ 90 y buenas prácticas ≥ 90; el rendimiento se anota en el informe sin umbral. Solo en `chromium-1440`
// (`npm run test:lighthouse`), en el trabajo de CI «Accesibilidad y Lighthouse». Los informes quedan en `test-results/lighthouse/`.
import { randomUUID } from "node:crypto";

import type { TestInfo } from "@playwright/test";

import { WEB_URL } from "./helpers/env";
import { pngFile, uniqueName } from "./helpers/files";
import { expect, settle, test } from "./helpers/fixtures";
import { READING_TIMEOUT, text, uploadAndOpen } from "./helpers/gastos";
import { audit, failedAudits, THRESHOLDS, type FormFactor, type LighthouseScores } from "./helpers/lighthouse";

const FORMS: FormFactor[] = ["mobile", "desktop"];

// Lighthouse tarda unos 10-20 s por medición y aquí hay dos por pantalla.
test.describe.configure({ timeout: 180_000 });

test.beforeEach(({}, testInfo) => {
  test.skip(testInfo.project.name !== "chromium-1440", "Lighthouse se mide una vez, con Chromium (SPEC-W-016 D-02).");
});

type Session = Parameters<typeof audit>[3];

/** Mide `path` en móvil y escritorio, anota las notas en el informe y comprueba los umbrales de D-01. */
async function measure(testInfo: TestInfo, name: string, path: string, session?: Session): Promise<void> {
  const rows: string[] = [];
  const failures: string[] = [];
  for (const form of FORMS) {
    const scores: LighthouseScores = await audit(`${WEB_URL}${path}`, form, name, session);
    // Lo medido es la pantalla pedida: sin la sesión, una pantalla privada acabaría en /login y también sacaría 100.
    expect(scores.finalPath, `Lighthouse debe medir ${path}, no otra pantalla`).toBe(path);
    rows.push(`${name} · ${form}: accesibilidad ${scores.accessibility}, buenas prácticas ${scores.bestPractices}, rendimiento ${scores.performance}`);
    if (scores.accessibility < THRESHOLDS.accessibility) failures.push(`${form} accesibilidad ${scores.accessibility} (${failedAudits(name, form, "accessibility").join(", ")})`);
    if (scores.bestPractices < THRESHOLDS.bestPractices) failures.push(`${form} buenas prácticas ${scores.bestPractices} (${failedAudits(name, form, "best-practices").join(", ")})`);
  }
  testInfo.annotations.push(...rows.map((description) => ({ type: "lighthouse", description })));
  await testInfo.attach(`lighthouse ${name}`, { body: rows.join("\n"), contentType: "text/plain" });
  console.log(rows.join("\n"));
  expect(failures, `umbrales de Lighthouse (accesibilidad y buenas prácticas ≥ 90) en ${path}`).toEqual([]);
}

test("lighthouse · /login sin sesión", async ({}, testInfo) => {
  await measure(testInfo, "login", "/login");
});

const SIGNED_IN: [string, string][] = [
  ["inicio", "/inicio"],
  ["facturas", "/facturas"],
  ["gastos", "/gastos"],
  ["gastos-nuevo", "/gastos/nuevo"],
  ["trimestres-303", "/trimestres"],
  ["trimestres-130", "/trimestres?model=130"],
];

for (const [name, path] of SIGNED_IN) {
  test(`lighthouse · ${path}`, async ({ gastosPage: page, gastosUser }, testInfo) => {
    await settle(page);
    await measure(testInfo, name, path, gastosUser.storageState);
  });
}

test("lighthouse · /facturas/[id] de una factura emitida", async ({ gastosPage: page, gastosUser, biller }, testInfo) => {
  const issued = await biller.invoices.issue({ client_id: biller.clients.national.id, concept: `Lighthouse ${randomUUID().slice(0, 8)}`, base_cents: 76_543 });
  await settle(page);
  await measure(testInfo, "factura-detalle", `/facturas/${issued.id}`, gastosUser.storageState);
});

test("lighthouse · /gastos/[id] de un documento en revisión", async ({ gastosPage: page, gastosUser }, testInfo) => {
  const id = await uploadAndOpen(page, pngFile(uniqueName("lighthouse-revision", "png"), "fixture:invoice_ok"));
  await expect(text(page, "Lectura completa")).toBeVisible({ timeout: READING_TIMEOUT });
  await settle(page);
  await measure(testInfo, "gasto-revision", `/gastos/${id}`, gastosUser.storageState);
});
