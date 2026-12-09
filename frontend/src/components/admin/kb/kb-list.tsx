import Link from "next/link";

import { TAG } from "@/components/scope-badge";
import { formatWhen } from "@/lib/gestor";
import { formatDate } from "@/lib/invoices";
import { KB_KIND_LABEL, KB_STATUS_LABEL, KB_TAB_LABEL, kbDocumentHref, type KbStatus, type KbSummary } from "@/lib/kb";

const LINK = "font-semibold text-action underline underline-offset-2 hover:text-action-hover [overflow-wrap:anywhere]";
const KIND_STYLE = "bg-action-soft text-action-hover";
const META = "text-[13px] text-ink-soft";

// El estado y el tipo siempre van escritos; el color solo refuerza.
const STATE_STYLE: Record<KbStatus, string> = {
  published: "bg-status-ok-bg text-status-ok",
  draft: "bg-paper text-ink-soft",
  retired: "bg-status-error-bg text-status-error",
};

function Kind({ document }: { document: KbSummary }) {
  return (
    <span className={`${TAG} ${KIND_STYLE}`}>
      <span className="sr-only">Tipo: </span>
      {KB_KIND_LABEL[document.kind]}
    </span>
  );
}

function State({ document }: { document: KbSummary }) {
  return (
    <span className={`${TAG} ${STATE_STYLE[document.status]}`}>
      <span className="sr-only">Estado: </span>
      {KB_STATUS_LABEL[document.status]}
    </span>
  );
}

const source = (document: KbSummary): string => document.publisher ?? "—";
const validity = (document: KbSummary): string => (document.valid_as_of === null ? "—" : formatDate(document.valid_as_of));

/**
 * Los documentos de una pestaña, solo metadatos (el texto se ve en la página del documento). Tarjetas en móvil y tabla en escritorio (`min-[1280px]`, como el
 * resto de listas): las dos están en la página y una va oculta con `display:none`. Los títulos son texto del administrador: se parten, nunca desbordan.
 */
export function KbList({ documents, status }: { documents: KbSummary[]; status: KbStatus }) {
  if (documents.length === 0) {
    return (
      <p className="rounded-panel border border-rule bg-sheet px-5 py-6 text-center text-ink-soft">
        {status === "published" ? "Todavía no hay documentos publicados: el asistente no tiene ninguno." : `No hay documentos en «${KB_TAB_LABEL[status]}».`}
      </p>
    );
  }
  return (
    <>
      <ul className="grid gap-3 min-[1280px]:hidden [grid-template-columns:repeat(auto-fill,minmax(min(100%,320px),1fr))]">
        {documents.map((document) => (
          <li key={document.id} className="grid content-start gap-2 rounded-panel border border-rule bg-sheet p-4">
            <p>
              <Link href={kbDocumentHref(document.id)} className={LINK}>
                {document.title}
              </Link>
            </p>
            <p className="flex flex-wrap gap-2">
              <Kind document={document} />
              <State document={document} />
            </p>
            <p className={META}>Organismo: {source(document)}</p>
            <p className={META}>Vigencia: {validity(document)}</p>
            <p className={META}>
              Versión {document.version} · Actualizado el {formatWhen(document.updated_at)}
            </p>
          </li>
        ))}
      </ul>
      <div className="hidden min-[1280px]:block">
        <table className="w-full border-collapse text-left text-[15px]">
          <caption className="sr-only">Documentos de la base de conocimiento: {KB_TAB_LABEL[status].toLowerCase()}</caption>
          <thead>
            <tr className="border-b border-rule-strong text-[13px] text-ink-soft">
              <th scope="col" className="py-2 pr-4 font-semibold">
                Documento
              </th>
              <th scope="col" className="py-2 pr-4 font-semibold">
                Tipo
              </th>
              <th scope="col" className="py-2 pr-4 font-semibold">
                Estado
              </th>
              <th scope="col" className="py-2 pr-4 font-semibold">
                Organismo
              </th>
              <th scope="col" className="py-2 pr-4 font-semibold">
                Vigencia
              </th>
              <th scope="col" className="py-2 pr-4 font-semibold">
                Versión
              </th>
              <th scope="col" className="py-2 font-semibold">
                Actualizado
              </th>
            </tr>
          </thead>
          <tbody>
            {documents.map((document) => (
              <tr key={document.id} className="border-b border-rule align-top hover:bg-sheet">
                <th scope="row" className="max-w-[26rem] py-3 pr-4">
                  <Link href={kbDocumentHref(document.id)} className={LINK}>
                    {document.title}
                  </Link>
                </th>
                <td className="py-3 pr-4">
                  <Kind document={document} />
                </td>
                <td className="py-3 pr-4">
                  <State document={document} />
                </td>
                <td className="py-3 pr-4 [overflow-wrap:anywhere]">{source(document)}</td>
                <td className="py-3 pr-4 whitespace-nowrap">{validity(document)}</td>
                <td className="py-3 pr-4">{document.version}</td>
                <td className="py-3 whitespace-nowrap text-ink-soft">{formatWhen(document.updated_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
