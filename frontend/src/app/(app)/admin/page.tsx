import type { Metadata } from "next";
import Link from "next/link";

import { Portada } from "@/components/portada";
import { requireRole } from "@/lib/session";

// Depende de la sesión en cada navegación (ver el layout de (app)): no es «instantánea» y no se valida como tal.
export const instant = false;

export const metadata: Metadata = { title: "Administración" };

const LINK = "font-semibold text-action underline underline-offset-2 hover:text-action-hover";

export default async function AdminPage() {
  const me = await requireRole("admin");
  return (
    <>
      <Portada
        me={me}
        intro="Esta es la portada de administración. Gestionas cuentas y contenidos de la plataforma; no tienes acceso a los datos financieros de nadie."
        upcoming={[]}
      />
      <ul className="grid gap-3 text-ink-soft">
        <li>
          <Link href="/admin/cuentas" className={LINK}>
            Gestiona las cuentas
          </Link>
          : cambia el rol de una cuenta, suspéndela o reactívala.
        </li>
        <li>
          <Link href="/admin/conocimiento" className={LINK}>
            Gestiona la base de conocimiento
          </Link>
          : redacta, publica y retira los documentos que consulta el asistente.
        </li>
      </ul>
    </>
  );
}
