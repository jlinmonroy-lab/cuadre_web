// Lecturas de la base de conocimiento para los Server Components (list_kb_documents, get_kb_document, get_kb_sync). Corren en el servidor con el token de la
// sesión. Un 401 cierra la sesión con aviso, un 403 lleva a /403, un 404 es «no encontrado» y cualquier otro fallo es «servicio no disponible»
// (app/error.tsx): nunca se enseña el cuerpo de un error.
import "server-only";

import { notFound } from "next/navigation";

import { authenticatedApi, failRead } from "@/lib/api-actions";
import { isKbId, type KbDocument, type KbStatus, type KbSummary, type KbSync } from "@/lib/kb";
import { ServiceUnavailableError } from "@/lib/session";

/** Los documentos de un estado (como mucho 200, los más recientes, sin el texto: D-15). */
export async function listKbDocuments(status: KbStatus): Promise<KbSummary[]> {
  const api = await authenticatedApi();
  let result;
  try {
    result = await api.GET("/api/admin/knowledge", { params: { query: { status } } });
  } catch {
    throw new ServiceUnavailableError();
  }
  if (result.data) return result.data;
  return failRead(result.response.status);
}

/** Un documento completo, con su texto. Un id que no es UUID ni se pregunta a la API. */
export async function getKbDocument(id: string): Promise<KbDocument> {
  if (!isKbId(id)) notFound();
  const api = await authenticatedApi();
  let result;
  try {
    result = await api.GET("/api/admin/knowledge/{document_id}", { params: { path: { document_id: id } } });
  } catch {
    throw new ServiceUnavailableError();
  }
  if (result.data) return result.data;
  if (result.response.status === 404) notFound();
  return failRead(result.response.status);
}

/** Si el asistente tiene la última revisión de la base de conocimiento. */
export async function getKbSync(): Promise<KbSync> {
  const api = await authenticatedApi();
  let result;
  try {
    result = await api.GET("/api/admin/knowledge-sync");
  } catch {
    throw new ServiceUnavailableError();
  }
  if (result.data) return result.data;
  return failRead(result.response.status);
}
