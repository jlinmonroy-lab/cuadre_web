import type { Metadata } from "next";

import { AccountFilters, AccountPages } from "@/components/admin/account-filters";
import { AccountsList } from "@/components/admin/accounts-list";
import { ActivityPanel } from "@/components/admin/activity-panel";
import { parseAccountsQuery } from "@/lib/admin";
import { listAccountActivity, listAccounts } from "@/lib/admin-api";
import { roleLabel } from "@/lib/roles";
import { requireRole } from "@/lib/session";

// Depende de la sesión en cada navegación (ver el layout de (app)): no es «instantánea» y no se valida como tal.
export const instant = false;

export const metadata: Metadata = { title: "Cuentas" };

export default async function CuentasPage(props: PageProps<"/admin/cuentas">) {
  const me = await requireRole("admin"); // el autónomo y el gestor van a /403; la API vuelve a decidirlo
  const query = parseAccountsQuery(await props.searchParams);
  const [accounts, activity] = await Promise.all([listAccounts(query), listAccountActivity(query)]);

  return (
    <>
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1>Cuentas</h1>
          <p className="mt-1 max-w-[70ch] text-ink-soft">
            Cambia el rol de una cuenta, suspéndela o reactívala. El cambio rige en su siguiente petición. Para dar de alta a un gestor, que se registre como autónomo y
            cámbiale aquí el rol.
          </p>
        </div>
        <span className="rounded-full bg-action-soft px-2.5 py-0.5 text-[13px] font-semibold whitespace-nowrap text-action-hover">{roleLabel(me.role)}</span>
      </header>
      <p className="mb-6 max-w-[70ch] rounded-md border border-rule bg-sheet px-3 py-2.5 text-[14px] text-ink-soft">
        No ves datos financieros de nadie: solo los datos de cada cuenta y lo que se hace con ellas.
      </p>
      <div className="grid gap-8">
        <section aria-labelledby="cuentas" className="grid gap-4">
          <h2 id="cuentas" className="text-lg">
            Cuentas de la plataforma
          </h2>
          <AccountFilters query={query} />
          <AccountsList accounts={accounts.items} meId={me.id} />
          <AccountPages query={query} nextCursor={accounts.next_cursor} />
        </section>
        <section aria-labelledby="cambios" className="grid gap-3">
          <h2 id="cambios" className="text-lg">
            Cambios recientes
          </h2>
          <ActivityPanel items={activity.items} nextCursor={activity.next_cursor} query={query} />
        </section>
      </div>
    </>
  );
}
