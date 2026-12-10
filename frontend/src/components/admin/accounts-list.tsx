import { AccountActions } from "@/components/admin/account-actions";
import { TAG } from "@/components/scope-badge";
import { STATUS_LABEL, STATUS_TONE, type Account, type Tone } from "@/lib/admin";
import { formatWhen } from "@/lib/gestor";
import { roleLabel } from "@/lib/roles";

// El estado y el rol siempre van escritos; el color solo refuerza el estado.
const TONE_STYLE: Record<Tone, string> = {
  ok: "bg-status-ok-bg text-status-ok",
  closed: "bg-status-error-bg text-status-error",
};

const ROLE_STYLE = "bg-action-soft text-action-hover";

function RoleTag({ account }: { account: Account }) {
  return (
    <span className={`${TAG} ${ROLE_STYLE}`}>
      <span className="sr-only">Rol: </span>
      {roleLabel(account.role)}
    </span>
  );
}

function StatusTag({ account }: { account: Account }) {
  return (
    <span className={`${TAG} ${TONE_STYLE[STATUS_TONE[account.status]]}`}>
      <span className="sr-only">Estado: </span>
      {STATUS_LABEL[account.status]}
    </span>
  );
}

/** La propia cuenta no se modifica (el servidor responde 409): no lleva acciones. */
function Actions({ account, own }: { account: Account; own: boolean }) {
  if (own) return <p className="text-[13px] text-ink-soft">Tu cuenta: no puedes cambiar tu propio rol ni tu estado.</p>;
  return <AccountActions account={account} />;
}

const NAME = "text-[13px] text-ink-soft [overflow-wrap:anywhere]";

/**
 * Las cuentas, solo metadatos (D3): correo, nombre, rol, estado y alta. Tarjetas en móvil y tabla en escritorio (`min-[1280px]`, como el resto de
 * listas): las dos están en la página y una va oculta con `display:none`. Rol y estado van en texto; el correo largo se parte, nunca desborda.
 */
export function AccountsList({ accounts, meId }: { accounts: Account[]; meId: string }) {
  if (accounts.length === 0) {
    return <p className="rounded-panel border border-rule bg-sheet px-5 py-6 text-center text-ink-soft">No hay cuentas con esos filtros.</p>;
  }
  return (
    <>
      <ul className="grid gap-3 min-[1280px]:hidden [grid-template-columns:repeat(auto-fill,minmax(min(100%,320px),1fr))]">
        {accounts.map((account) => (
          <li key={account.id} className="grid content-start gap-2 rounded-panel border border-rule bg-sheet p-4">
            <p className="font-semibold [overflow-wrap:anywhere]">{account.email}</p>
            {account.display_name ? <p className={NAME}>{account.display_name}</p> : null}
            <p className="flex flex-wrap gap-2">
              <RoleTag account={account} />
              <StatusTag account={account} />
            </p>
            <p className="text-[13px] text-ink-soft">Alta el {formatWhen(account.created_at)}</p>
            <Actions account={account} own={account.id === meId} />
          </li>
        ))}
      </ul>
      <div className="hidden min-[1280px]:block">
        <table className="w-full border-collapse text-left text-[15px]">
          <caption className="sr-only">Cuentas de la plataforma, la más reciente primero</caption>
          <thead>
            <tr className="border-b border-rule-strong text-[13px] text-ink-soft">
              <th scope="col" className="py-2 pr-4 font-semibold">
                Cuenta
              </th>
              <th scope="col" className="py-2 pr-4 font-semibold">
                Rol
              </th>
              <th scope="col" className="py-2 pr-4 font-semibold">
                Estado
              </th>
              <th scope="col" className="py-2 pr-4 font-semibold">
                Alta
              </th>
              <th scope="col" className="py-2 font-semibold">
                Acciones
              </th>
            </tr>
          </thead>
          <tbody>
            {accounts.map((account) => (
              <tr key={account.id} className="border-b border-rule align-top hover:bg-sheet">
                <th scope="row" className="py-3 pr-4 font-semibold [overflow-wrap:anywhere]">
                  {account.email}
                  {account.display_name ? <span className={`block font-normal ${NAME}`}>{account.display_name}</span> : null}
                </th>
                <td className="py-3 pr-4">
                  <RoleTag account={account} />
                </td>
                <td className="py-3 pr-4">
                  <StatusTag account={account} />
                </td>
                <td className="py-3 pr-4 whitespace-nowrap text-ink-soft">{formatWhen(account.created_at)}</td>
                <td className="w-[19rem] py-3">
                  <Actions account={account} own={account.id === meId} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
