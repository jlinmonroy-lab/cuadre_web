import { redirect } from "next/navigation";

import { requireRole } from "@/lib/session";

// El asistente ya no tiene pantalla propia: vive en una ventana flotante en todos los apartados (SPEC-W-021). Las direcciones antiguas (también con
// `?c=`) llevan a la portada con la ventana abierta (D-07); el gestor y el administrador siguen yendo a /403.
export const instant = false;

export default async function AsistentePage() {
  await requireRole("usuario");
  redirect("/inicio?asistente=abierto");
}
