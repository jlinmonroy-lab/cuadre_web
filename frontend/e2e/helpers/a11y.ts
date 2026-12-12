// SPEC-W-016 D-03 · axe-core con las reglas de WCAG 2.1 A y AA. Cero infracciones de cualquier impacto, salvo las excepciones de
// `AXE_EXCEPTIONS`, que nombran la regla, el selector y el motivo y están copiadas en el Anexo B de la spec. Nunca se desactiva una regla
// entera ni se excluye una zona sin que figure aquí.
//
// El mensaje de un fallo da la regla, el impacto, cuántos elementos y los dos primeros selectores; nunca el HTML (podría llevar datos de la
// cuenta). El resultado completo de axe se adjunta al informe de la prueba.
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

export const AXE_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] as const;

export type AxeException = { rule: string; selector: string; reason: string };

/** Excepciones aceptadas (Anexo B de SPEC-W-016). Vacía mientras no haga falta ninguna. */
export const AXE_EXCEPTIONS: readonly AxeException[] = [];

export async function expectNoAxeViolations(page: Page, options: { label?: string } = {}): Promise<void> {
  let builder = new AxeBuilder({ page }).withTags([...AXE_TAGS]);
  for (const exception of AXE_EXCEPTIONS) builder = builder.exclude(exception.selector);
  const results = await builder.analyze();
  const label = options.label ?? new URL(page.url()).pathname;
  await test.info().attach(`axe ${label}`, { body: JSON.stringify(results.violations, null, 2), contentType: "application/json" });
  const lines = results.violations.map(
    (violation) =>
      `${violation.id} (${violation.impact ?? "?"}) · ${violation.nodes.length} elemento(s) · ${violation.nodes
        .slice(0, 2)
        .map((node) => node.target.join(" "))
        .join(" | ")}`,
  );
  expect(lines, `infracciones de accesibilidad (WCAG 2.1 AA) en ${label}`).toEqual([]);
}
