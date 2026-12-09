import Link from "next/link";

import { KB_STATUSES, KB_TAB_LABEL, kbListHref, type KbStatus } from "@/lib/kb";

/**
 * Las pestañas de la lista: Publicados, Borradores y Retirados. Son enlaces (no `role="tab"`): la pestaña vive en la dirección, se recorren con el teclado como
 * cualquier enlace y funcionan sin JavaScript. La elegida lleva `aria-current` y se distingue también por la forma (fondo oscuro), no solo por el color.
 */
export function KbTabs({ current }: { current: KbStatus }) {
  return (
    <nav aria-label="Estados de los documentos">
      <ul className="m-0 flex list-none flex-wrap gap-1.5 p-0">
        {KB_STATUSES.map((status) => (
          <li key={status}>
            <Link
              href={kbListHref(status)}
              aria-current={status === current ? "page" : undefined}
              className={`inline-block rounded-lg border px-3.5 py-2 font-semibold ${
                status === current ? "border-ink bg-ink text-sheet" : "border-rule-strong bg-sheet text-ink hover:bg-paper"
              }`}
            >
              {KB_TAB_LABEL[status]}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
