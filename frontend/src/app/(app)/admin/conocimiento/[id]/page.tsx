import type { Metadata } from "next";
import Link from "next/link";

import { KbDocumentActions } from "@/components/admin/kb/kb-actions";
import { KbForm } from "@/components/admin/kb/kb-form";
import { KbNotice } from "@/components/admin/kb/kb-notice";
import { SyncStatus } from "@/components/admin/kb/sync-status";
import { TAG } from "@/components/scope-badge";
import { formatWhen } from "@/lib/gestor";
import { formatDate } from "@/lib/invoices";
import { KB_KIND_LABEL, KB_STATUS_LABEL, isEditable, parseKbNotice, safeSourceUrl, type KbStatus } from "@/lib/kb";
import { getKbDocument, getKbSync } from "@/lib/kb-api";
import { requireRole } from "@/lib/session";

// Depende de la sesión en cada navegación (ver el layout de (app)): no es «instantánea» y no se valida como tal.
export const instant = false;

export const metadata: Metadata = { title: "Documento de la base de conocimiento" };

const STATE_STYLE: Record<KbStatus, string> = {
  published: "bg-status-ok-bg text-status-ok",
  draft: "bg-paper text-ink-soft",
  retired: "bg-status-error-bg text-status-error",
};

const LINK = "font-semibold text-action underline underline-offset-2 hover:text-action-hover";

export default async function DocumentoPage(props: PageProps<"/admin/conocimiento/[id]">) {
  await requireRole("admin"); // el autónomo y el gestor van a /403; la API vuelve a decidirlo
  const { id } = await props.params;
  const notice = parseKbNotice(await props.searchParams);
  const [document, sync] = await Promise.all([getKbDocument(id), getKbSync()]);
  const url = safeSourceUrl(document.url);
  const editable = isEditable(document.status);

  return (
    <>
      <p className="mb-3 text-[15px]">
        <Link href="/admin/conocimiento" className={LINK}>
          ← Volver a la base de conocimiento
        </Link>
      </p>
      <header className="mb-6 grid gap-2">
        <h1 className="[overflow-wrap:anywhere]">{document.title}</h1>
        <p className="flex flex-wrap items-center gap-2">
          <span className={`${TAG} bg-action-soft text-action-hover`}>
            <span className="sr-only">Tipo: </span>
            {KB_KIND_LABEL[document.kind]}
          </span>
          <span className={`${TAG} ${STATE_STYLE[document.status]}`}>
            <span className="sr-only">Estado: </span>
            {KB_STATUS_LABEL[document.status]}
          </span>
          <span className="text-[13px] text-ink-soft">Versión {document.version}</span>
        </p>
      </header>

      <div className="grid gap-6">
        <KbNotice text={notice} />
        <SyncStatus sync={sync} />

        {editable ? (
          <section aria-labelledby="borrador" className="grid gap-4">
            <h2 id="borrador" className="text-lg">
              Borrador
            </h2>
            <p className="max-w-[70ch] text-ink-soft">
              Este borrador no lo ve el asistente. Publícalo cuando esté listo: si es una versión nueva, la anterior se retira. No pegues datos personales ni de clientes.
            </p>
            <KbForm document={document} />
          </section>
        ) : (
          <section aria-labelledby="contenido" className="grid max-w-3xl gap-4">
            <h2 id="contenido" className="text-lg">
              Contenido
            </h2>
            <p className="text-ink-soft">
              {document.status === "published"
                ? "Este documento está publicado y no se edita: para cambiarlo, crea una versión nueva."
                : "Este documento está retirado y no se edita: para recuperarlo, crea una versión nueva."}
            </p>
            <dl className="grid gap-3 text-[15px] [grid-template-columns:repeat(auto-fill,minmax(240px,1fr))]">
              {document.publisher !== null ? (
                <div>
                  <dt className="text-[13px] font-semibold text-ink-soft">Organismo</dt>
                  <dd className="[overflow-wrap:anywhere]">{document.publisher}</dd>
                </div>
              ) : null}
              {document.url !== null ? (
                <div>
                  <dt className="text-[13px] font-semibold text-ink-soft">Enlace a la fuente</dt>
                  <dd className="[overflow-wrap:anywhere]">
                    {url !== null ? (
                      <a href={url} target="_blank" rel="noopener noreferrer" className={LINK}>
                        {url}
                      </a>
                    ) : (
                      document.url
                    )}
                  </dd>
                </div>
              ) : null}
              {document.valid_as_of !== null ? (
                <div>
                  <dt className="text-[13px] font-semibold text-ink-soft">Vigencia</dt>
                  <dd>{formatDate(document.valid_as_of)}</dd>
                </div>
              ) : null}
              <div>
                <dt className="text-[13px] font-semibold text-ink-soft">{document.status === "retired" ? "Retirado el" : "Publicado el"}</dt>
                <dd>{formatWhen(document.status === "retired" ? document.retired_at : document.published_at)}</dd>
              </div>
            </dl>
            <div className="grid gap-1.5">
              <h3 className="text-[13px] font-semibold text-ink-soft">Texto</h3>
              {/* Texto plano del administrador: React lo escapa y `pre-wrap` conserva sus saltos de línea. Nunca HTML ni Markdown (D-24). */}
              <pre className="rounded-lg border border-rule bg-sheet p-4 font-sans text-[15px] whitespace-pre-wrap [overflow-wrap:anywhere]">{document.body}</pre>
            </div>
          </section>
        )}

        <section aria-labelledby="acciones" className="grid gap-3">
          <h2 id="acciones" className="text-lg">
            Acciones
          </h2>
          <KbDocumentActions id={document.id} status={document.status} />
        </section>
      </div>
    </>
  );
}
