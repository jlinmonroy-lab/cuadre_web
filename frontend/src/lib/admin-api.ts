// Lecturas de la administración para los Server Components (list_accounts, list_account_activity). Corren en el servidor con el token de la sesión.
// Un 401 cierra la sesión con aviso, un 403 lleva a /403 y cualquier otro fallo es «servicio no disponible» (app/error.tsx): nunca se enseña el
// cuerpo de un error. Un cursor que la API no acepta (una dirección manipulada) devuelve a la primera página de esa lista.
import "server-only";

import { redirect } from "next/navigation";

import type { components } from "@/api/schema";
import { accountsHref, type AccountsQuery } from "@/lib/admin";
import { authenticatedApi, failRead } from "@/lib/api-actions";
import { ServiceUnavailableError } from "@/lib/session";

export type AccountPage = components["schemas"]["AccountPage"];
export type AccountActivityPage = components["schemas"]["AccountActivityPage"];

/** Una página de cuentas, la más reciente primero, con los filtros de la dirección. Solo metadatos: ningún dato financiero. */
export async function listAccounts(query: AccountsQuery): Promise<AccountPage> {
  const api = await authenticatedApi();
  let result;
  try {
    result = await api.GET("/api/admin/accounts", {
      params: { query: { role: query.role, status: query.status, q: query.q, cursor: query.cursor } },
    });
  } catch {
    throw new ServiceUnavailableError();
  }
  if (result.data) return result.data;
  if (query.cursor && result.response.status === 422) redirect(accountsHref(query, { cursor: undefined }));
  return failRead(result.response.status);
}

/** Una página de «Cambios recientes»: los eventos de categoría `account`, el más reciente primero. */
export async function listAccountActivity(query: AccountsQuery): Promise<AccountActivityPage> {
  const api = await authenticatedApi();
  let result;
  try {
    result = await api.GET("/api/admin/activity", { params: { query: { cursor: query.actividad } } });
  } catch {
    throw new ServiceUnavailableError();
  }
  if (result.data) return result.data;
  if (query.actividad && result.response.status === 422) redirect(accountsHref(query, { actividad: undefined }));
  return failRead(result.response.status);
}
