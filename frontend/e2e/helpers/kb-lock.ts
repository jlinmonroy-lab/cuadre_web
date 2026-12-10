// Exclusión entre pruebas que PUBLICAN o RETIRAN documentos de la base de conocimiento (SPEC-W-015 hito 7, D-26).
//
// La base de conocimiento es GLOBAL: una sola `kb_sync` y una instantánea con todo lo publicado. Si dos pruebas publican a la vez (dos proyectos o dos workers), cada
// una vería los avisos de sincronización de la otra («Pendiente de sincronizar» porque la otra publicó un documento que hace fallar al agente) y la revisión subiría
// bajo sus pies. Playwright no ordena pruebas de proyectos distintos, así que el cerrojo es del sistema de archivos: crear un directorio es atómico y falla si ya existe,
// de modo que sirve entre procesos (workers) de la misma máquina y también en el CI.
//
// Solo lo piden las pruebas que publican o retiran (el fixture `kb` de `admin.spec.ts`); las que crean y descartan borradores no lo necesitan: un borrador no entra en
// la instantánea. Un cerrojo que deja una prueba caída caduca a los 3 minutos (más que ninguna prueba). Límite conocido: si dos esperas lo declaran caducado a la vez,
// una puede borrar el cerrojo recién tomado por la otra; solo ocurre tras una caída y a lo sumo hace que dos pruebas coincidan una vez.
import { mkdirSync, rmSync, statSync } from "node:fs";
import os from "node:os";
import path from "node:path";

const LOCK = path.join(os.tmpdir(), "cuadre-e2e-kb.lock");
const STALE_MS = 3 * 60_000;

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

/** Espera a ser la única prueba que publica y devuelve cómo soltar el cerrojo (idempotente). */
export async function acquireKbLock(timeoutMs = 280_000): Promise<() => void> {
  const started = Date.now();
  for (;;) {
    try {
      mkdirSync(LOCK);
      let released = false;
      return () => {
        if (released) return;
        released = true;
        rmSync(LOCK, { recursive: true, force: true });
      };
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code !== "EEXIST") throw error;
    }
    try {
      if (Date.now() - statSync(LOCK).mtimeMs > STALE_MS) {
        rmSync(LOCK, { recursive: true, force: true });
        continue;
      }
    } catch {
      continue; // el cerrojo se soltó entre el `mkdir` y el `stat`: se intenta tomar otra vez
    }
    if (Date.now() - started > timeoutMs) throw new Error("No se pudo tomar el cerrojo de la base de conocimiento: otra prueba lleva demasiado tiempo publicando.");
    await sleep(200 + Math.random() * 300);
  }
}
