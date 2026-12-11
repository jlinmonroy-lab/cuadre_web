// Estado de la ventana flotante del asistente (SPEC-W-021 §5.2, D-02 y D-07). Sin dependencias ni alias: lo ejecutan directamente los tests.
import { isUuid } from "./chat.ts";

export const DOCK_KEY = "cuadre.asistente";
/** `/asistente` redirige a `/inicio?asistente=abierto` (D-07): la ventana se abre y el parámetro se quita de la dirección. */
export const OPEN_PARAM = "asistente";
export const OPEN_VALUE = "abierto";

export type DockState = { open: boolean; conversationId: string | null };

export const CLOSED: DockState = { open: false, conversationId: null };

/** Lo guardado en `sessionStorage`, o minimizada y sin conversación si falta o no es válido (JSON roto, tipos erróneos o un id que no es un uuid). */
export function parseDockState(raw: string | null): DockState {
  if (raw === null) return CLOSED;
  let value: unknown;
  try {
    value = JSON.parse(raw);
  } catch {
    return CLOSED;
  }
  if (typeof value !== "object" || value === null || Array.isArray(value)) return CLOSED;
  const { open, conversationId } = value as Record<string, unknown>;
  if (typeof open !== "boolean") return CLOSED;
  if (conversationId !== null && !isUuid(conversationId)) return CLOSED;
  return { open, conversationId: conversationId as string | null };
}

export function serializeDockState(state: DockState): string {
  return JSON.stringify({ open: state.open, conversationId: state.conversationId });
}

/** Si la dirección trae `?asistente=abierto`, la ventana se abre y se devuelve la dirección sin ese parámetro (con el resto intacto). */
export function consumeOpenParam(href: string): { open: boolean; cleaned: string | null } {
  const url = new URL(href);
  if (url.searchParams.get(OPEN_PARAM) !== OPEN_VALUE) return { open: false, cleaned: null };
  url.searchParams.delete(OPEN_PARAM);
  return { open: true, cleaned: `${url.pathname}${url.search}${url.hash}` };
}
