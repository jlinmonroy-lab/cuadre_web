// Comprobaciones de maquetación y accesibilidad que comparten `responsive.spec.ts` y `gastos-subida.spec.ts` (T2-11, AC-10).
import { expect, type Page } from "@playwright/test";

/** El documento no puede ser más ancho que la ventana: nada obliga a hacer scroll horizontal. */
export async function expectNoHorizontalScroll(page: Page): Promise<void> {
  const { scrollWidth, innerWidth } = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  }));
  expect(scrollWidth, "la anchura del documento no puede superar la de la ventana").toBeLessThanOrEqual(innerWidth);
}

/**
 * Todo campo de formulario tiene una etiqueta asociada: la de `labels`, un `<label for>` con su id o un `<label>` que lo contiene (la misma definición
 * de HTML). No se confía solo en `labels`: WebKit la devolvió vacía de vez en cuando con el `<label for>` en su sitio (SPEC-W-016 B.3).
 */
export async function expectEveryFieldLabelled(page: Page): Promise<void> {
  const unlabelled = await page.locator("input:not([type=hidden]), select, textarea").evaluateAll((fields) =>
    fields
      .filter((field) => {
        const control = field as HTMLInputElement;
        if (control.labels?.length) return false;
        if (control.id && document.querySelector(`label[for="${CSS.escape(control.id)}"]`)) return false;
        return control.closest("label") === null;
      })
      .map((field) => field.id || field.getAttribute("name")),
  );
  expect(unlabelled, "campos sin etiqueta asociada").toEqual([]);
}
