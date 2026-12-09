import Link from "next/link";

import { accountsHref, describeAccountActivity, type AccountActivityEntry, type AccountsQuery } from "@/lib/admin";
import { formatWhen } from "@/lib/gestor";

const LINK = "font-semibold text-action underline underline-offset-2 hover:text-action-hover";

/**
 * «Cambios recientes»: lo último que se ha hecho con las cuentas y con la base de conocimiento, lo más reciente primero. Cada frase se redacta en la
 * interfaz (la API solo da la acción, los correos y los metadatos: nunca el texto de un documento). Se pagina con enlaces, con su propio cursor
 * (`?actividad=`), sin estado en el navegador, y se conservan los filtros de la lista de cuentas.
 */
export function ActivityPanel({ items, nextCursor, query }: { items: AccountActivityEntry[]; nextCursor: string | null; query: AccountsQuery }) {
  const isFirstPage = query.actividad === undefined;
  if (items.length === 0) {
    return <p className="text-ink-soft">{isFirstPage ? "Todavía no hay cambios." : "No hay más cambios."}</p>;
  }
  return (
    <div className="grid max-w-3xl gap-4">
      <ol className="grid gap-2">
        {items.map((entry) => (
          <li key={entry.id} className="grid gap-0.5 rounded-md border border-rule bg-sheet px-3 py-2.5">
            <p className="[overflow-wrap:anywhere]">{describeAccountActivity(entry).text}</p>
            <p className="text-[13px] text-ink-soft">
              <time dateTime={entry.occurred_at}>{formatWhen(entry.occurred_at)}</time>
            </p>
          </li>
        ))}
      </ol>
      <nav aria-label="Páginas de cambios recientes" className="flex flex-wrap gap-x-6 gap-y-2 text-[15px]">
        {nextCursor !== null ? (
          <Link href={accountsHref(query, { actividad: nextCursor })} className={LINK}>
            Ver cambios anteriores
          </Link>
        ) : null}
        {!isFirstPage ? (
          <Link href={accountsHref(query, { actividad: undefined })} className={LINK}>
            Volver a lo más reciente
          </Link>
        ) : null}
      </nav>
    </div>
  );
}
