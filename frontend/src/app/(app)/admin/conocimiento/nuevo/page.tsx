import type { Metadata } from "next";
import Link from "next/link";

import { KbForm } from "@/components/admin/kb/kb-form";
import { requireRole } from "@/lib/session";

// Depende de la sesión en cada navegación (ver el layout de (app)): no es «instantánea» y no se valida como tal.
export const instant = false;

export const metadata: Metadata = { title: "Nuevo documento" };

export default async function NuevoDocumentoPage() {
  await requireRole("admin"); // el autónomo y el gestor van a /403; la API vuelve a decidirlo
  return (
    <>
      <p className="mb-3 text-[15px]">
        <Link href="/admin/conocimiento" className="font-semibold text-action underline underline-offset-2 hover:text-action-hover">
          ← Volver a la base de conocimiento
        </Link>
      </p>
      <header className="mb-6">
        <h1>Nuevo documento</h1>
        <p className="mt-1 max-w-[70ch] text-ink-soft">
          Se crea como borrador: el asistente no lo ve hasta que lo publiques. No pegues datos personales ni de clientes.
        </p>
      </header>
      <KbForm document={null} />
    </>
  );
}
