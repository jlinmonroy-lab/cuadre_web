import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { ACCOUNT_STATUSES, SEARCH_MAX, STATUS_LABEL, accountsHref, type AccountsQuery } from "@/lib/admin";
import { ROLES, roleLabel } from "@/lib/roles";

const LINK = "font-semibold text-action underline underline-offset-2 hover:text-action-hover";

/**
 * Búsqueda por correo, rol y estado. Es un formulario `GET` normal: funciona sin JavaScript, el filtro vive en la dirección
 * (`?q=&role=&status=`) y la lista la lee el servidor. Cambiar un filtro vuelve a la primera página (no lleva el cursor).
 */
export function AccountFilters({ query }: { query: AccountsQuery }) {
  const filtering = query.q !== undefined || query.role !== undefined || query.status !== undefined;
  return (
    <form method="get" action="/admin/cuentas" className="flex flex-wrap items-end gap-3" aria-label="Filtros de la lista de cuentas">
      <div className="grid gap-1.5">
        <Label htmlFor="filtro-q" className="text-[13px] font-semibold text-ink-soft">
          Buscar por correo
        </Label>
        <Input id="filtro-q" name="q" type="search" maxLength={SEARCH_MAX} defaultValue={query.q ?? ""} autoComplete="off" className="w-64" />
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="filtro-role" className="text-[13px] font-semibold text-ink-soft">
          Rol
        </Label>
        <NativeSelect id="filtro-role" name="role" defaultValue={query.role ?? ""} className="w-44">
          <option value="">Todos</option>
          {ROLES.map((role) => (
            <option key={role} value={role}>
              {roleLabel(role)}
            </option>
          ))}
        </NativeSelect>
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="filtro-status" className="text-[13px] font-semibold text-ink-soft">
          Estado
        </Label>
        <NativeSelect id="filtro-status" name="status" defaultValue={query.status ?? ""} className="w-44">
          <option value="">Todos</option>
          {ACCOUNT_STATUSES.map((status) => (
            <option key={status} value={status}>
              {STATUS_LABEL[status]}
            </option>
          ))}
        </NativeSelect>
      </div>
      <Button type="submit" variant="outline">
        Aplicar filtros
      </Button>
      {filtering ? (
        <Link href="/admin/cuentas" className={`${LINK} pb-2 text-[15px]`}>
          Quitar filtros
        </Link>
      ) : null}
    </form>
  );
}

/** Los enlaces de página de la lista de cuentas: se conservan los filtros y la posición de «Cambios recientes». */
export function AccountPages({ query, nextCursor }: { query: AccountsQuery; nextCursor: string | null }) {
  if (nextCursor === null && query.cursor === undefined) return null;
  return (
    <nav aria-label="Páginas de cuentas" className="flex flex-wrap gap-x-6 gap-y-2 text-[15px]">
      {nextCursor !== null ? (
        <Link href={accountsHref(query, { cursor: nextCursor })} className={LINK}>
          Ver más antiguas
        </Link>
      ) : null}
      {query.cursor !== undefined ? (
        <Link href={accountsHref(query, { cursor: undefined })} className={LINK}>
          Volver a las más recientes
        </Link>
      ) : null}
    </nav>
  );
}
