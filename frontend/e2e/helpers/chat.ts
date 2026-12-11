// Lo que comparten las pruebas del asistente (`chat.spec.ts`): marcadores para el agente de E2E, abrir la ventana flotante (SPEC-W-021), enviar y
// localizar.
//
// Los textos están escritos a mano, no importados de `src/lib/chat.ts`: son el oráculo. Si alguien cambia un texto de la aplicación, estas pruebas
// deben avisar. Ojo con los localizadores (ver `gastos.ts`): con `cacheComponents` Next 16 deja ocultas las pantallas visitadas, así que lo que no
// sea `getByRole` pasa por `shown`.
import { randomUUID } from "node:crypto";

import type { Locator, Page } from "@playwright/test";

import { expect, settle } from "./fixtures";
import { shown } from "./gastos";

export const NOTICE = "Cuadre orienta, no asesora. Para decidir sobre tu caso, consulta a tu gestor o a un asesor.";
export const EMPTY_THREAD = "Aún no has preguntado nada. Escribe tu duda abajo y te respondo con fuentes oficiales.";
export const NO_SOURCE_NOTE = "Esta respuesta no cita ninguna fuente oficial: tómala solo como orientación.";
export const INTERRUPTED_NOTE = "Respuesta interrumpida: esto es lo que llegó antes de cortarse.";
export const UNAVAILABLE = "El servicio no está disponible ahora mismo. Inténtalo de nuevo en unos segundos.";
export const GENERIC_ERROR = "El asistente no ha podido terminar la respuesta.";
export const MISSING = "No encontramos esa conversación. Puedes empezar una nueva o abrir otra de la lista.";
/** La clave de `sessionStorage` donde la ventana recuerda si está abierta y qué conversación muestra (SPEC-W-021 §5.2). */
export const DOCK_KEY = "cuadre.asistente";

/** El primer y el segundo trozo de `answer_with_citation`, por separado: el segundo no puede verse antes de tiempo. */
export const CITATION_FIRST = "Si el cliente es una empresa de la UE con NIF-IVA válido,";
export const CITATION_SECOND = "debe incluir la mención «Inversión del sujeto pasivo» [1].";
export const CITATION_TITLE = "Real Decreto 1619/2012, Reglamento por el que se regulan las obligaciones de facturación";
export const CITATION_URL = "https://www.boe.es/buscar/act.php?id=BOE-A-2012-14696";
/** El primer trozo de `answer_length`. */
export const LENGTH_FIRST = "La factura simplificada solo puede emitirse en los casos que fija el reglamento:";

export type Script = {
  fixture: string;
  /** Desde la 2.ª petición de esa conversación se sirve este (para «Reintentar»). */
  then?: string;
  /** Milisegundos de pausa antes de cada frame (el agente de E2E los acota a 5 s). */
  pace?: number;
};

/** Una etiqueta única por prueba: el título de la conversación sale de la primera pregunta y la cuenta es la del worker. */
export const newTag = (): string => randomUUID().slice(0, 8);

/** El texto que se escribe: la etiqueta y los marcadores que leerá el agente de E2E (`backend/tests/agents/e2e_server.py`). */
export function question(tag: string, script: Script): string {
  return `Pregunta ${tag} [fixture:${script.fixture}]${script.then ? `[then:${script.then}]` : ""}${script.pace ? `[pace=${script.pace}]` : ""}`;
}

export const field = (page: Page): Locator => shown(page.getByLabel("Tu pregunta", { exact: true }));
export const sendButton = (page: Page): Locator => page.getByRole("button", { name: "Enviar", exact: true });
export const stopButton = (page: Page): Locator => page.getByRole("button", { name: "Detener", exact: true });
/** Los mensajes del hilo: `article` con nombre «Tú» o «Asistente». */
export const mine = (page: Page): Locator => page.getByRole("article", { name: "Tú", exact: true });
export const replies = (page: Page): Locator => page.getByRole("article", { name: "Asistente", exact: true });
/** El hilo entero: `aria-busy` es `true` mientras se espera o llega una respuesta. */
export const thread = (page: Page): Locator => page.getByRole("region", { name: "Conversación con el asistente" });
export const notices = (page: Page): Locator => shown(page.getByText(NOTICE, { exact: true }));
export const alerts = (container: Locator | Page, text: string): Locator => container.getByRole("alert").filter({ hasText: text });

/** La ventana flotante abierta (SPEC-W-021 D-05) y el botón que la abre cuando está minimizada. */
export const dock = (page: Page): Locator => page.getByRole("dialog", { name: "Asistente", exact: true });
export const launcher = (page: Page): Locator => page.getByRole("button", { name: /^Asistente( · escribiendo…)?$/ });

/** Abre la ventana del asistente. Si la página aún no está en la app, entra en `/gastos` (cualquier apartado del autónomo vale: la ventana está en todos). */
export async function openAssistant(page: Page): Promise<void> {
  await settle(page); // no se navega con una petición RSC a medias (ver `settle`)
  if (!page.url().startsWith("http")) await page.goto("/gastos");
  if (!(await dock(page).isVisible())) await launcher(page).click();
  await expect(dock(page)).toBeVisible();
  await expect(field(page)).toBeVisible();
  await hydrated(page);
}

/**
 * Espera a que el campo responda a React: el contador, que depende de su estado, sigue lo que se escribe. La ventana ya solo se pinta en el navegador
 * (no hay HTML del servidor que hidratar), pero la comprobación es barata y evita un `fill` perdido si cambia.
 */
async function hydrated(page: Page): Promise<void> {
  await expect(async () => {
    await field(page).fill(""); // si ya está en «x», un segundo `fill("x")` no cambia nada y React no se entera
    await field(page).fill("x");
    await expect(shown(page.getByText(/^1 de 2000 caracteres/))).toBeVisible({ timeout: 500 });
  }).toPass({ timeout: 15_000 });
  await field(page).fill("");
  await expect(shown(page.getByText(/^0 de 2000 caracteres/))).toBeVisible();
}

/** Recarga sin una petición RSC a medias (la de una valoración o un borrado): Firefox y WebKit la cuentan como error de red (ver `settle`). La ventana
 * se vuelve a abrir sola con su conversación (D-02). */
export async function reload(page: Page): Promise<void> {
  await settle(page);
  await page.waitForTimeout(500); // `networkidle` no ve una petición que Next aún no ha lanzado (precarga de un enlace, refresco): se mira otra vez
  await settle(page);
  await page.reload();
}

/** Escribe y pulsa «Enviar». */
export async function send(page: Page, text: string): Promise<void> {
  await field(page).fill(text);
  await sendButton(page).click();
}

/** Espera a que no haya respuesta en curso: el hilo ya no está ocupado y vuelve «Enviar». */
export async function finished(page: Page): Promise<void> {
  await expect(thread(page)).toHaveAttribute("aria-busy", "false");
  await expect(sendButton(page)).toBeVisible();
}

/** Lo que la ventana recuerda en `sessionStorage` (SPEC-W-021 §5.2). */
export async function dockState(page: Page): Promise<{ open?: boolean; conversationId?: string | null }> {
  return page.evaluate((key) => JSON.parse(window.sessionStorage.getItem(key) ?? "{}") as { open?: boolean; conversationId?: string | null }, DOCK_KEY);
}

/** Tras el primer mensaje de una conversación nueva la ventana la recuerda (la dirección ya no cambia): devuelve ese id. */
export async function conversationId(page: Page): Promise<string> {
  await expect.poll(async () => (await dockState(page)).conversationId ?? "").toMatch(/^[0-9a-f-]{36}$/);
  return (await dockState(page)).conversationId ?? "";
}

const listToggle = (page: Page): Locator => dock(page).getByRole("button", { name: /^Conversaciones( \(\d+\))?$/ });

/** Despliega la lista de conversaciones de la ventana si no lo está. */
export async function openList(page: Page): Promise<void> {
  if ((await listToggle(page).getAttribute("aria-expanded")) !== "true") await listToggle(page).click();
  await expect(listToggle(page)).toHaveAttribute("aria-expanded", "true");
}

export const conversationLink = (page: Page, tag: string): Locator =>
  dock(page).getByRole("list", { name: "Tus conversaciones" }).getByRole("button").filter({ hasText: tag });

/** Abre la conversación de esta etiqueta desde la lista de la ventana. */
export async function openConversation(page: Page, tag: string): Promise<void> {
  await openList(page);
  await conversationLink(page, tag).click();
  await expect(listToggle(page)).toHaveAttribute("aria-expanded", "false");
  await expect(thread(page)).toBeVisible();
}
