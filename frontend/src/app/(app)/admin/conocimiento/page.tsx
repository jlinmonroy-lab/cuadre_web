import type { Metadata } from "next";
import Link from "next/link";

import { KbList } from "@/components/admin/kb/kb-list";
import { KbNotice } from "@/components/admin/kb/kb-notice";
import { KbTabs } from "@/components/admin/kb/kb-tabs";
import { SyncStatus } from "@/components/admin/kb/sync-status";
import { KB_LIST_LIMIT, KB_TAB_LABEL, parseKbNotice, parseKbStatus } from "@/lib/kb";
import { getKbSync, listKbDocuments } from "@/lib/kb-api";
import { roleLabel } from "@/lib/roles";
import { requireRole } from "@/lib/session";

// Depende de la sesión en cada navegación (ver el layout de (app)): no es «instantánea» y no se valida como tal.
export const instant = false;

export const metadata: Metadata = { title: "Base de conocimiento" };

export default async function ConocimientoPage(props: PageProps<"/admin/conocimiento">) {
  const me = await requireRole("admin"); // el autónomo y el gestor van a /403; la API vuelve a decidirlo
  const params = await props.searchParams;
  const status = parseKbStatus(params);
  const notice = parseKbNotice(params);
  const [documents, sync] = await Promise.all([listKbDocuments(status), getKbSync()]);

  return (
    <>
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1>Base de conocimiento</h1>
          <p className="mt-1 max-w-[70ch] text-ink-soft">
            Los documentos que consulta el asistente. Un documento solo llega al asistente cuando lo publicas; un publicado no se edita: se crea una versión nueva.
          </p>
        </div>
        <span className="rounded-full bg-action-soft px-2.5 py-0.5 text-[13px] font-semibold whitespace-nowrap text-action-hover">{roleLabel(me.role)}</span>
      </header>
      <p className="mb-6 max-w-[70ch] rounded-md border border-rule bg-sheet px-3 py-2.5 text-[14px] text-ink-soft">
        No pegues datos personales ni de clientes: el texto se envía al asistente tal cual.
      </p>
      <div className="grid gap-6">
        <KbNotice text={notice} />
        <SyncStatus sync={sync} />
        <section aria-labelledby="documentos" className="grid gap-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 id="documentos" className="text-lg">
              Documentos
            </h2>
            <Link
              href="/admin/conocimiento/nuevo"
              className="inline-flex h-8 items-center rounded-lg bg-primary px-2.5 text-sm font-semibold text-primary-foreground hover:bg-primary/80 focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
            >
              Nuevo documento
            </Link>
          </div>
          <KbTabs current={status} />
          <KbList documents={documents} status={status} />
          {documents.length >= KB_LIST_LIMIT ? (
            <p className="text-[13px] text-ink-soft">
              Se enseñan los {KB_LIST_LIMIT} más recientes de «{KB_TAB_LABEL[status]}»; puede haber más antiguos que no salen aquí.
            </p>
          ) : null}
        </section>
      </div>
    </>
  );
}
