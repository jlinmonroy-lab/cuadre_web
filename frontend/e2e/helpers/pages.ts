// Las páginas que recorren `responsive.spec.ts` y `anchos.spec.ts` (SPEC-W-001 AC-14, SPEC-W-016 AC-05 a AC-08) y la comprobación de la barra.
import { expect, type Page } from "@playwright/test";

import type { RoleKey } from "./env";

/** La barra lateral aparece desde 901 px; por debajo, barra superior (docs/cuadre-interfaz.html, `--breakpoint-nav`). */
export const NAV_BREAKPOINT = 901;

export const ANONYMOUS_PAGES = ["/login", "/registro", "/recuperar"];

export const SIGNED_IN_PAGES: [RoleKey, string][] = [
  ["alicia", "/inicio"],
  ["alicia", "/gastos"],
  ["alicia", "/gastos/nuevo"],
  ["alicia", "/perfil"],
  ["alicia", "/clientes"],
  ["alicia", "/facturas"],
  ["alicia", "/trimestres"],
  ["alicia", "/trimestres?model=130"],
  ["alicia", "/mensual"],
  ["alicia", "/reporte"],
  ["alicia", "/gestor"],
  ["alicia", "/asistente"],
  ["alicia", "/403"],
  ["gina", "/cartera"],
  ["adan", "/admin"],
  ["adan", "/admin/cuentas"],
  ["adan", "/admin/conocimiento"],
  ["adan", "/admin/conocimiento/nuevo"],
];

/** La barra está en su sitio para `width`: arriba y a todo el ancho por debajo de 901 px; a la izquierda y de 232 px desde 901. «Cerrar sesión», a la vista. */
export async function expectShellInPlace(page: Page, width: number): Promise<void> {
  const aside = page.getByRole("complementary");
  const main = page.getByRole("main");
  const asideBox = (await aside.boundingBox())!;
  const mainBox = (await main.boundingBox())!;

  if (width < NAV_BREAKPOINT) {
    // Barra superior: ocupa todo el ancho, está arriba y el contenido va debajo.
    expect(asideBox.y, `a ${width} px la barra va arriba`).toBeLessThanOrEqual(1);
    expect(Math.round(asideBox.width), `a ${width} px la barra ocupa todo el ancho`).toBe(width);
    expect(mainBox.y).toBeGreaterThanOrEqual(asideBox.y + asideBox.height - 1);
  } else {
    // Barra lateral de 232 px; el contenido a su derecha.
    expect(Math.round(asideBox.width), `a ${width} px la barra es lateral`).toBe(232);
    expect(mainBox.x).toBeGreaterThanOrEqual(asideBox.x + asideBox.width - 1);
  }

  // «Cerrar sesión» siempre a la vista (en el prototipo se ocultaba en móvil; la spec exige poder cerrar sesión).
  await expect(page.getByRole("button", { name: "Cerrar sesión" })).toBeInViewport();
}
