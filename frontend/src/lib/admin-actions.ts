"use server";

// Server Actions de las cuentas: cambiar el rol y suspender o reactivar. Son CORTAS (no esperan a ningún servicio externo). Todo lo que reciben es
// entrada no confiable (las Server Actions son POST públicos y el proxy no las ve): se valida la forma aquí, se comprueba la sesión y la API vuelve a
// decidir (403 a quien ya no es administrador, 404 a la cuenta que no existe, 409 a quien intenta modificarse a sí mismo). Ninguna regla de
// acceso vive aquí. El correo de una cuenta no se escribe en ningún registro.
import { refresh } from "next/cache";

import { parseRoleChange, parseStatusChange, roleChangedMessage, statusChangedMessage } from "@/lib/admin";
import { authenticatedApi, problemOf } from "@/lib/api-actions";
import type { FormState } from "@/lib/form-state";
import { isUuid } from "@/lib/gestor";
import { SERVICE_UNAVAILABLE } from "@/lib/problems";

const UNAVAILABLE: FormState = { status: "error", message: SERVICE_UNAVAILABLE.message };
const UNKNOWN_ACCOUNT: FormState = { status: "error", message: "No encontramos esa cuenta." };

/** «Cambiar rol»: el rol rige en la siguiente petición de esa cuenta. Nunca se cambia el propio (la API responde 409). */
export async function setAccountRole(accountId: string, role: string): Promise<FormState> {
  if (!isUuid(accountId)) return UNKNOWN_ACCOUNT;
  const change = parseRoleChange(accountId, role);
  if (change === null) return { status: "error", message: "Elige el nuevo rol de la lista." };
  const api = await authenticatedApi();
  let result;
  try {
    result = await api.POST("/api/admin/accounts/{account_id}/role", {
      params: { path: { account_id: change.id } },
      body: { role: change.role },
    });
  } catch {
    return UNAVAILABLE;
  }
  if (result.data) {
    refresh();
    return { status: "sent", message: roleChangedMessage(change.role) };
  }
  const problem = problemOf(result.response, result.error);
  // Una cuenta que ya no existe o que cambió a la vez: la lista cambió, se recarga para que lo diga.
  if (problem.status === 404 || problem.status === 409) refresh();
  return { status: "error", message: problem.message };
}

/** «Suspender» y «Reactivar»: una cuenta suspendida recibe 403 `account_suspended` en su siguiente petición. Nunca la propia. */
export async function setAccountStatus(accountId: string, status: string): Promise<FormState> {
  if (!isUuid(accountId)) return UNKNOWN_ACCOUNT;
  const change = parseStatusChange(accountId, status);
  if (change === null) return { status: "error", message: "No se ha podido cambiar el estado de la cuenta." };
  const api = await authenticatedApi();
  let result;
  try {
    result = await api.POST("/api/admin/accounts/{account_id}/status", {
      params: { path: { account_id: change.id } },
      body: { status: change.status },
    });
  } catch {
    return UNAVAILABLE;
  }
  if (result.data) {
    refresh();
    return { status: "sent", message: statusChangedMessage(change.status) };
  }
  const problem = problemOf(result.response, result.error);
  if (problem.status === 404 || problem.status === 409) refresh();
  return { status: "error", message: problem.message };
}
