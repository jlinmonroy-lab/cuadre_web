// Administración de cuentas en la interfaz (SPEC-W-015 §5.6, hito 5). Puro: lo ejecutan directamente los tests.
//
// La interfaz MUESTRA lo que dice el servidor: los metadatos de cada cuenta y los cambios recientes. Aquí solo se leen los filtros de la dirección
// (entrada no confiable: lo desconocido se ignora y nunca llega a la API), se redactan frases y se validan los datos de las acciones. Nada de lo que
// llega por la red se refleja sin pasar por una lista cerrada o por un formato. Sin ningún dato financiero (D3).
import type { components } from "@/api/schema";
import { isUuid, parseCursor } from "./gestor.ts";
import type { Role } from "./roles.ts";
import { ROLES, isRole, roleLabel } from "./roles.ts";

export type Account = components["schemas"]["Account"];
export type AccountActivityEntry = components["schemas"]["AccountActivityEntry"];
export type AccountStatus = Account["status"];

// --- Estados --------------------------------------------------------------------------------------------------------------------

export const ACCOUNT_STATUSES = ["active", "suspended"] as const;

export const STATUS_LABEL: Record<AccountStatus, string> = { active: "Activa", suspended: "Suspendida" };

export function isAccountStatus(value: unknown): value is AccountStatus {
  return typeof value === "string" && (ACCOUNT_STATUSES as readonly string[]).includes(value);
}

/** Cómo se pinta el estado (además del texto, que siempre se escribe): `ok` = puede entrar, `closed` = suspendida. */
export type Tone = "ok" | "closed";
export const STATUS_TONE: Record<AccountStatus, Tone> = { active: "ok", suspended: "closed" };

// --- Filtros y paginación en la dirección ---------------------------------------------------------------------------------------

export const SEARCH_MAX = 100;
const ACCOUNT_CURSOR = /^[A-Za-z0-9_-]{1,200}$/;
// Los caracteres de control no son búsqueda: se quitan. Los espacios de los extremos no cuentan.
const CONTROL = /[\u0000-\u001f\u007f]/g;

/** Lo que dice la dirección de `/admin/cuentas`: cada parte es opcional y ya viene validada. */
export type AccountsQuery = {
  role?: Role;
  status?: AccountStatus;
  q?: string;
  /** Cursor opaco de la lista de cuentas (`?cursor=`). */
  cursor?: string;
  /** Cursor numérico de «Cambios recientes» (`?actividad=`). */
  actividad?: string;
};

type Params = Record<string, string | string[] | undefined>;

const firstOf = (value: string | string[] | undefined): string | undefined => (Array.isArray(value) ? value[0] : value);

/**
 * Los parámetros de la dirección, o nada: un rol o un estado fuera de la lista, un cursor con otra forma o una búsqueda vacía cuentan como «sin
 * filtro». La búsqueda se recorta a 100 caracteres (el límite de la API) y no lleva caracteres de control; los especiales (`%`, `_`) se envían tal cual:
 * la API los trata como literales.
 */
export function parseAccountsQuery(params: Params): AccountsQuery {
  const query: AccountsQuery = {};
  const role = firstOf(params["role"]);
  if (isRole(role)) query.role = role;
  const status = firstOf(params["status"]);
  if (isAccountStatus(status)) query.status = status;
  const q = firstOf(params["q"])?.replace(CONTROL, "").trim().slice(0, SEARCH_MAX).trim();
  if (q) query.q = q;
  const cursor = firstOf(params["cursor"]);
  if (cursor !== undefined && ACCOUNT_CURSOR.test(cursor)) query.cursor = cursor;
  const actividad = parseCursor(firstOf(params["actividad"]));
  if (actividad !== undefined) query.actividad = actividad;
  return query;
}

const QUERY_KEYS = ["role", "status", "q", "cursor", "actividad"] as const;

/**
 * La dirección de `/admin/cuentas` con `query` y los `changes` encima. Un cambio `undefined`, `null` o vacío quita ese parámetro. El orden de los
 * parámetros es siempre el mismo y todo va codificado.
 */
export function accountsHref(query: AccountsQuery, changes: Partial<Record<keyof AccountsQuery, string | null | undefined>> = {}): string {
  const merged: Partial<Record<keyof AccountsQuery, string | null | undefined>> = { ...query, ...changes };
  const search = new URLSearchParams();
  for (const key of QUERY_KEYS) {
    const value = merged[key];
    if (value !== undefined && value !== null && value !== "") search.set(key, value);
  }
  const text = search.toString();
  return text === "" ? "/admin/cuentas" : `/admin/cuentas?${text}`;
}

// --- Acciones sobre una cuenta --------------------------------------------------------------------------------------------------

/** Los roles a los que se puede pasar desde `current`: los otros dos, en el orden de la lista. */
export function otherRoles(current: Role): Role[] {
  return ROLES.filter((role) => role !== current);
}

/** Una acción llega de un formulario público (Server Action): solo se reenvía a la API con un id UUID y un rol de la lista. */
export function parseRoleChange(accountId: unknown, role: unknown): { id: string; role: Role } | null {
  return isUuid(accountId) && isRole(role) ? { id: accountId, role } : null;
}

export function parseStatusChange(accountId: unknown, status: unknown): { id: string; status: AccountStatus } | null {
  return isUuid(accountId) && isAccountStatus(status) ? { id: accountId, status } : null;
}

/** El mensaje de éxito de «Suspender» (`suspended`) o «Reactivar» (`active`). */
export const statusChangedMessage = (status: AccountStatus): string => (status === "suspended" ? "Cuenta suspendida." : "Cuenta reactivada.");

/** Lo que dice cada paso de «Suspender» y «Reactivar» para una cuenta en `status`. */
export type StatusToggle = { target: AccountStatus; button: string; prompt: string; confirm: string; done: string };

export function statusToggle(status: AccountStatus, email: string): StatusToggle {
  return status === "active"
    ? {
        target: "suspended",
        button: "Suspender",
        prompt: `¿Suspender la cuenta de ${email}? No podrá entrar hasta que la reactives.`,
        confirm: "Sí, suspender",
        done: statusChangedMessage("suspended"),
      }
    : {
        target: "active",
        button: "Reactivar",
        prompt: `¿Reactivar la cuenta de ${email}?`,
        confirm: "Sí, reactivar",
        done: statusChangedMessage("active"),
      };
}

/** Qué cambia al pasar de `from` a `to`, en una línea: la persona lo lee antes de confirmar. Rige en la siguiente petición de esa cuenta. */
export function roleChangeNote(from: Role, to: Role): string {
  if (to === "admin") return "Un administrador gestiona las cuentas y los contenidos del asistente; no ve datos financieros de nadie.";
  if (from === "admin") return "Deja de ser administrador en su siguiente petición.";
  if (from === "gestor") return "Pierde el acceso de gestor a sus autónomos en su siguiente petición.";
  return "Podrá aceptar invitaciones de autónomos como gestor.";
}

export const roleChangedMessage = (role: Role): string => `Rol cambiado a ${roleLabel(role).toLowerCase()}.`;

// --- Cambios recientes ----------------------------------------------------------------------------------------------------------

export type ActivityLine = { text: string };

const roleOf = (value: unknown): Role | null => (isRole(value) ? value : null);
const statusOf = (value: unknown): AccountStatus | null => (isAccountStatus(value) ? value : null);

// Son `Map` y no objetos: una acción como «constructor» o «__proto__» no puede resolver por la cadena de prototipos.
const KB_TEXT = new Map([
  ["kb.document_saved", "guardó un documento de la base de conocimiento"],
  ["kb.document_published", "publicó un documento de la base de conocimiento"],
  ["kb.document_retired", "retiró un documento de la base de conocimiento"],
  ["kb.document_discarded", "descartó un borrador de la base de conocimiento"],
]);

/**
 * La frase de un cambio reciente. Los roles y estados de `metadata` solo se enseñan si son de las listas cerradas; una acción desconocida no se refleja
 * (sale «Actividad en las cuentas»). Los correos son de cuentas de la plataforma, que el administrador ya ve.
 */
export function describeAccountActivity(entry: AccountActivityEntry): ActivityLine {
  const who = entry.actor_email ?? "Un administrador";
  const target = entry.target_email ?? "una cuenta";
  switch (entry.action) {
    case "account.created":
      return { text: `Se creó la cuenta de ${target}` };
    case "account.role_changed": {
      const from = roleOf(entry.metadata["from"]);
      const to = roleOf(entry.metadata["to"]);
      const change = from !== null && to !== null ? `: ${roleLabel(from)} → ${roleLabel(to)}` : "";
      return { text: `${who} cambió el rol de ${target}${change}` };
    }
    case "account.status_changed": {
      const to = statusOf(entry.metadata["to"]);
      if (to === "suspended") return { text: `${who} suspendió la cuenta de ${target}` };
      if (to === "active") return { text: `${who} reactivó la cuenta de ${target}` };
      return { text: `${who} cambió el estado de la cuenta de ${target}` };
    }
    case "kb.synced":
      return {
        text:
          entry.metadata["ok"] === true
            ? `${who} sincronizó la base de conocimiento con el asistente`
            : `${who} intentó sincronizar la base de conocimiento con el asistente y no se pudo`,
      };
    default: {
      const kb = KB_TEXT.get(entry.action);
      return { text: kb !== undefined ? `${who} ${kb}` : "Actividad en las cuentas" };
    }
  }
}
