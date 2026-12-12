// SPEC-W-016 D-01 y D-02 · Lighthouse desde Playwright. Bloquean accesibilidad ≥ 90 y buenas prácticas ≥ 90; el rendimiento se mide y se informa.
//
// Lighthouse abre su propia pestaña en el contexto POR DEFECTO del navegador al que se conecta por el puerto de depuración. Por eso cada medición
// lanza un Chromium con contexto persistente (que es el contexto por defecto) y le añade las cookies de la sesión: así la pestaña de Lighthouse
// entra con sesión. Los informes se guardan en `test-results/lighthouse/` (cuentas sintéticas, sin datos reales).
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";

import { chromium, type BrowserContext } from "@playwright/test";

export const THRESHOLDS = { accessibility: 90, bestPractices: 90 } as const; // D-01: el rendimiento se informa, no bloquea

export type LighthouseScores = { accessibility: number; bestPractices: number; performance: number; finalPath: string };
export type FormFactor = "mobile" | "desktop";

type StorageState = Awaited<ReturnType<BrowserContext["storageState"]>>;

export const REPORT_DIR = path.join(__dirname, "..", "..", "test-results", "lighthouse");

const SCREENS = {
  mobile: { mobile: true, width: 390, height: 844, deviceScaleFactor: 3, disabled: false },
  desktop: { mobile: false, width: 1440, height: 900, deviceScaleFactor: 1, disabled: false },
} as const;

async function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const server = createServer();
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      server.close(() => (typeof address === "object" && address ? resolve(address.port) : reject(new Error("sin puerto libre"))));
    });
  });
}

const score = (value: number | null | undefined): number => Math.round((value ?? 0) * 100);

/** Mide `url` con Lighthouse en la forma indicada, con la sesión de `storageState` si la hay, y guarda el informe HTML y JSON con el nombre `name`. */
export async function audit(url: string, form: FormFactor, name: string, storageState?: StorageState): Promise<LighthouseScores> {
  const { default: lighthouse } = await import("lighthouse");
  const port = await freePort();
  const profile = mkdtempSync(path.join(tmpdir(), "cuadre-lighthouse-"));
  const context = await chromium.launchPersistentContext(profile, {
    headless: true,
    args: [`--remote-debugging-port=${port}`, "--lang=es-ES"],
    locale: "es-ES",
    timezoneId: "Europe/Madrid",
  });
  try {
    if (storageState?.cookies.length) await context.addCookies(storageState.cookies);
    const result = await lighthouse(url, {
      port,
      output: ["html", "json"],
      logLevel: "error",
      onlyCategories: ["accessibility", "best-practices", "performance"],
      formFactor: form,
      screenEmulation: SCREENS[form],
      disableStorageReset: true,
      locale: "es",
    });
    if (!result) throw new Error(`Lighthouse no devolvió resultado para ${url}`);
    const { categories } = result.lhr;
    const scores: LighthouseScores = {
      accessibility: score(categories["accessibility"]?.score),
      bestPractices: score(categories["best-practices"]?.score),
      performance: score(categories["performance"]?.score),
      finalPath: (({ pathname, search }) => pathname + search)(new URL(result.lhr.finalDisplayedUrl)),
    };
    mkdirSync(REPORT_DIR, { recursive: true });
    const [html, json] = result.report as string[];
    writeFileSync(path.join(REPORT_DIR, `${name}-${form}.html`), html!);
    writeFileSync(path.join(REPORT_DIR, `${name}-${form}.json`), json!);
    return scores;
  } finally {
    await context.close();
    rmSync(profile, { recursive: true, force: true });
  }
}

/** Las auditorías que fallan, para el mensaje de un umbral no alcanzado (sin datos de la cuenta: solo identificadores de reglas). */
export function failedAudits(name: string, form: FormFactor, category: "accessibility" | "best-practices"): string[] {
  const report = JSON.parse(readFileSync(path.join(REPORT_DIR, `${name}-${form}.json`), "utf8")) as {
    categories: Record<string, { auditRefs: { id: string; weight: number }[] }>;
    audits: Record<string, { score: number | null }>;
  };
  return report.categories[category]!.auditRefs.filter((ref) => ref.weight > 0 && report.audits[ref.id]?.score !== null && (report.audits[ref.id]?.score ?? 1) < 1).map((ref) => ref.id);
}

