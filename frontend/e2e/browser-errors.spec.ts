// El vigilante de errores del navegador (`watchBrowserErrors`, que usan todas las pruebas) cuenta cualquier `console.error` o excepción de
// página, salvo dos ruidos del router de Next.js: la precarga RSC que WebKit registra cuando una navegación la cancela (primer CI, SPEC-W-003
// B.7) y el 404 con que el servidor contesta a una precarga (`Next-Router-Prefetch`) de un segmento que no se precarga (SPEC-W-016 B.11).
// Estas pruebas fijan los dos lados —lo que no cuenta y lo que sigue contando— con el propio motor: si un filtro se ensancha o desaparece, fallan.
//
// Usan el `test` de Playwright y no el de `helpers/fixtures`, cuyo `page` hace fallar la prueba al ver precisamente estos errores.
import { expect, test, type Page } from "@playwright/test";

import { watchBrowserErrors, withoutFailedResponses } from "./helpers/fixtures";

/** El mensaje tal como lo mostró el CI (Playwright separa «Fetch API cannot load http» de lo demás y se come una barra). */
const CANCELLED = "/localhost:3000/admin?_rsc=qPZzjMbbkwVJZ1Df due to access control checks.";

/**
 * Pide `path` con `fetch` y las cabeceras dadas, espera su 404 y devuelve si el navegador lo escribió en la consola. En una página que
 * existe, Next corrige el `_rsc` inventado con una redirección 307 que el `fetch` sigue con las mismas cabeceras.
 */
async function fetchNotFound(page: Page, path: string, headers: Record<string, string>): Promise<boolean> {
  const pathname = path.split("?")[0];
  const logged = page
    .waitForEvent("console", { predicate: (message) => message.type() === "error" && message.text().includes("Failed to load resource"), timeout: 5_000 })
    .then(() => true)
    .catch(() => false);
  // La página precarga sus propios enlaces (`/registro` enlaza a `/login`, y contesta 200): se espera el 404 de esta ruta.
  const answered = page.waitForResponse((response) => new URL(response.url()).pathname === pathname && response.status() === 404, { timeout: 10_000 });
  await page.evaluate(({ url, headers }) => void fetch(url, { headers }).catch(() => undefined), { url: path, headers });
  expect((await answered).status()).toBe(404);
  return logged;
}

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

test("el 404 con que Next contesta a una precarga del router no cuenta: es su forma de decir que el segmento no se precarga (W-016 B.11)", async ({
  page,
  browserName,
}) => {
  await page.goto("/registro");
  const errors = watchBrowserErrors(page);

  // La misma petición que dio el 404 intermitente de `auth.spec.ts` al cerrar sesión: una precarga de `/login`.
  const logged = await fetchNotFound(page, "/login?_rsc=e2e", { RSC: "1", "Next-Router-Prefetch": "1" });
  test.skip(!logged, `${browserName} no registra en la consola el 404 de un fetch`);

  expect(errors()).toEqual([]);
});

test("un 404 RSC que no es una precarga sigue contando", async ({ page, browserName }) => {
  await page.goto("/registro");
  const errors = watchBrowserErrors(page);

  const logged = await fetchNotFound(page, "/no-existe-e2e?_rsc=e2e", { RSC: "1" });
  test.skip(!logged, `${browserName} no registra en la consola el 404 de un fetch`);

  const problems = errors();
  expect(problems).toHaveLength(1);
  expect(problems[0]).toMatch(/^console\.error: Failed to load resource: .*404.*\(en \/no-existe-e2e; respuestas con error: .*404 \/no-existe-e2e\?_rsc\)$/);
});
