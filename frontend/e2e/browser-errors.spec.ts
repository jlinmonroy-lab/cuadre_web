// El vigilante de errores del navegador (`watchBrowserErrors`, que usan todas las pruebas) cuenta cualquier `console.error` o excepción de
// página, salvo la precarga RSC que WebKit registra cuando una navegación la cancela (primer CI, SPEC-W-003 B.7). Estas pruebas fijan los dos
// lados —lo que no cuenta y lo que sigue contando— con el propio motor: si el filtro se ensancha o desaparece, fallan.
//
// Usan el `test` de Playwright y no el de `helpers/fixtures`, cuyo `page` hace fallar la prueba al ver precisamente estos errores.
import { expect, test, type Page } from "@playwright/test";

import { watchBrowserErrors, withoutFailedResponses } from "./helpers/fixtures";

/** El mensaje tal como lo mostró el CI (Playwright separa «Fetch API cannot load http» de lo demás y se come una barra). */
const CANCELLED = "/localhost:3000/admin?_rsc=qPZzjMbbkwVJZ1Df due to access control checks.";

/** Lanza una excepción de página y espera a que el navegador la haya informado (el vigilante se suscribió antes, así que ya la ha visto). */
async function raise(page: Page, message: string): Promise<void> {
  const reported = page.waitForEvent("pageerror");
  await page.evaluate((text) => {
    setTimeout(() => {
      throw new Error(text);
    }, 0);
  }, message);
  await reported;
}

test("una precarga RSC cancelada: en WebKit no cuenta como error; en los demás motores sí", async ({ page, browserName }) => {
  await page.goto("/login");
  const errors = watchBrowserErrors(page);

  await raise(page, CANCELLED);

  expect(errors()).toEqual(browserName === "webkit" ? [] : [`pageerror: ${CANCELLED}`]);
});

test("cualquier otro error sigue contando, también en WebKit", async ({ page }) => {
  await page.goto("/login");
  const errors = watchBrowserErrors(page);
  const others = [
    "boom",
    "Fetch API cannot load http://localhost:3000/admin?_rsc=abc due to a network error.", // una precarga que falla por otra razón
    "Fetch API cannot load http://localhost:3000/api/me due to access control checks.", // el mismo motivo, pero no es una precarga RSC
  ];

  for (const message of others) await raise(page, message);
  const logged = page.waitForEvent("console", (message) => message.type() === "error");
  await page.evaluate((text) => console.error(text), CANCELLED); // como `console.error` tampoco se descarta
  await logged;

  expect(errors()).toEqual([...others.map((message) => `pageerror: ${message}`), `console.error: ${CANCELLED}`]);
});

test("un recurso que da 404 sigue contando y el mensaje nombra su ruta y su estado, sin la query", async ({ page, browserName }) => {
  await page.goto("/login");
  const errors = watchBrowserErrors(page);

  const logged = page
    .waitForEvent("console", { predicate: (message) => message.type() === "error" && message.text().includes("Failed to load resource"), timeout: 5_000 })
    .catch(() => null);
  const answered = page.waitForResponse((response) => response.url().includes("/no-existe-e2e.png"));
  await page.evaluate(() => {
    const image = document.createElement("img");
    image.src = "/no-existe-e2e.png?token=secreto-sintetico";
    image.alt = "";
    document.body.append(image);
  });
  expect((await answered).status()).toBe(404);
  // Firefox no escribe en la consola el 404 de una imagen; Chromium y WebKit sí, y es el mensaje que sale en el CI.
  test.skip(!(await logged), `${browserName} no registra en la consola el 404 de un recurso`);

  const problems = errors();
  expect(problems).toHaveLength(1);
  // `(en …)` es la ruta del recurso que falló (no la página); la lista dice además su estado y si llevaba query o era una precarga RSC.
  expect(problems[0]).toMatch(/^console\.error: Failed to load resource: .*404.*\(en \/no-existe-e2e\.png; respuestas con error: 404 \/no-existe-e2e\.png\?…\)$/);
  expect(problems[0]).not.toContain("secreto-sintetico");
  // Los errores esperados se comparan sin la lista: el patrón de siempre sigue casando (W-016 B.7).
  expect(withoutFailedResponses(problems[0] ?? "")).toMatch(/ \(en \/no-existe-e2e\.png\)$/);
});
