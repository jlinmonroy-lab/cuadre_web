"use server";

// Server Actions de la base de conocimiento: guardar el borrador (y, si se pide, publicarlo), descartarlo, retirarlo, crear una versión nueva y reintentar la
// sincronización. Todo lo que reciben es entrada no confiable (las Server Actions son POST públicos y el proxy no las ve): se valida la forma aquí, se
// comprueba la sesión y la API vuelve a decidir (403, 404, 409, 422 con su texto). Ninguna regla de la base de conocimiento vive aquí: la longitud, la URL, la
// vigencia y qué exige cada tipo los valida el servidor. Ni el título, ni el texto, ni la URL de un documento se escriben en ningún registro.
//
// Publicar y retirar esperan al agente DENTRO de la petición (hasta su presupuesto de tiempo: ADR-0016). Un fallo del agente no es un error de la acción:
// la publicación se mantiene y la pantalla siguiente dice «Pendiente de sincronizar» con el motivo. Esas dos acciones, y las que cambian de pantalla,
// terminan con una redirección que lleva el aviso por la dirección (lista cerrada): el formulario que las lanzó ya no está en pantalla.
import { refresh } from "next/cache";
import { redirect } from "next/navigation";

import { authenticatedApi, problemOf } from "@/lib/api-actions";
import type { FormState } from "@/lib/form-state";
import {
  fieldErrorsFromKbProblem,
  isKbId,
  kbDocumentHref,
  kbListHref,
  kbNoticeHref,
  syncNoticeKey,
  syncRetryMessage,
  toKbBody,
  valuesFromDocument,
  valuesFromKbForm,
} from "@/lib/kb";
import { SERVICE_UNAVAILABLE, type Problem } from "@/lib/problems";

const UNAVAILABLE: FormState = { status: "error", message: SERVICE_UNAVAILABLE.message };
const UNKNOWN_DOCUMENT: FormState = { status: "error", message: "No encontramos ese documento." };

/** Un error de la API para el formulario: con errores de campo, cada texto va junto a su campo y en el resumen. */
function failure(problem: Problem, values: Record<string, string>): FormState {
  const fieldErrors = fieldErrorsFromKbProblem(problem);
  return fieldErrors ? { status: "error", message: problem.message, fieldErrors, values } : { status: "error", message: problem.message, values };
}

/** Un documento que ya no existe o que ya no está en el estado esperado: la pantalla cambió, se recarga para que lo diga. */
const staleProblem = (problem: Problem): boolean => problem.status === 404 || problem.code === "kb_wrong_state";

/**
 * «Crear borrador» (sin `documentId`) y «Guardar borrador» o «Guardar y publicar» (con él). La intención llega en el botón que se pulsó (`intent=publish`). Publicar
 * guarda primero: si el servidor rechaza algo, no se publica nada y vuelven los errores y lo escrito. Un borrador nuevo solo se crea (se publica desde su página).
 */
export async function submitKbDraft(documentId: string | null, _previous: FormState, formData: FormData): Promise<FormState> {
  if (documentId !== null && !isKbId(documentId)) return UNKNOWN_DOCUMENT;
  const values = valuesFromKbForm((name) => formData.get(name));
  const publish = documentId !== null && formData.get("intent") === "publish";
  const api = await authenticatedApi();

  let saved;
  try {
    saved =
      documentId === null
        ? await api.POST("/api/admin/knowledge", { body: toKbBody(values) })
        : await api.PUT("/api/admin/knowledge/{document_id}", { params: { path: { document_id: documentId } }, body: toKbBody(values) });
  } catch {
    return { ...UNAVAILABLE, values };
  }
  if (!saved.data) {
    const problem = problemOf(saved.response, saved.error);
    if (staleProblem(problem)) refresh();
    return failure(problem, values);
  }
  const document = saved.data;
  if (documentId === null) redirect(kbNoticeHref(kbDocumentHref(document.id), "creado"));
  if (!publish) {
    refresh();
    return { status: "sent", message: "Borrador guardado.", values: valuesFromDocument(document) };
  }

  let published;
  try {
    published = await api.POST("/api/admin/knowledge/{document_id}/publish", { params: { path: { document_id: document.id } } });
  } catch {
    refresh();
    return { status: "error", message: `El borrador se ha guardado, pero no se ha podido publicar. ${UNAVAILABLE.message}`, values: valuesFromDocument(document) };
  }
  if (published.data) redirect(kbNoticeHref(kbDocumentHref(document.id), syncNoticeKey("publish", published.data.sync)));
  const problem = problemOf(published.response, published.error);
  refresh();
  return { status: "error", message: `El borrador se ha guardado, pero no se ha publicado. ${problem.message}`, values: valuesFromDocument(document) };
}

/** «Descartar» un borrador: se borra y no se puede recuperar. Un documento publicado o retirado no se descarta (`kb_wrong_state`). */
export async function discardKbDraft(documentId: string): Promise<FormState> {
  if (!isKbId(documentId)) return UNKNOWN_DOCUMENT;
  const api = await authenticatedApi();
  let result;
  try {
    result = await api.POST("/api/admin/knowledge/{document_id}/discard", { params: { path: { document_id: documentId } } });
  } catch {
    return UNAVAILABLE;
  }
  if (result.response.ok) redirect(kbNoticeHref(kbListHref("draft"), "descartado"));
  const problem = problemOf(result.response, result.error);
  if (staleProblem(problem)) refresh();
  return { status: "error", message: problem.message };
}

/** «Retirar» un documento publicado: el asistente deja de consultarlo cuando se sincroniza. */
export async function retireKbDocument(documentId: string): Promise<FormState> {
  if (!isKbId(documentId)) return UNKNOWN_DOCUMENT;
  const api = await authenticatedApi();
  let result;
  try {
    result = await api.POST("/api/admin/knowledge/{document_id}/retire", { params: { path: { document_id: documentId } } });
  } catch {
    return UNAVAILABLE;
  }
  if (result.data) redirect(kbNoticeHref(kbDocumentHref(documentId), syncNoticeKey("retire", result.data.sync)));
  const problem = problemOf(result.response, result.error);
  if (staleProblem(problem)) refresh();
  return { status: "error", message: problem.message };
}

/** «Nueva versión» de un documento publicado o retirado: crea un borrador y lleva a él. Con un borrador abierto ya, el servidor dice que no. */
export async function createKbVersion(documentId: string): Promise<FormState> {
  if (!isKbId(documentId)) return UNKNOWN_DOCUMENT;
  const api = await authenticatedApi();
  let result;
  try {
    result = await api.POST("/api/admin/knowledge/{document_id}/new-version", { params: { path: { document_id: documentId } } });
  } catch {
    return UNAVAILABLE;
  }
  if (result.data) redirect(kbNoticeHref(kbDocumentHref(result.data.id), "version"));
  const problem = problemOf(result.response, result.error);
  if (staleProblem(problem)) refresh();
  return { status: "error", message: problem.message };
}

/** «Reintentar» la sincronización: idempotente. Un fallo del agente no es un error de la acción: el estado sigue «Pendiente» y se dice por qué. */
export async function syncKnowledge(): Promise<FormState> {
  const api = await authenticatedApi();
  let result;
  try {
    result = await api.POST("/api/admin/knowledge-sync");
  } catch {
    return UNAVAILABLE;
  }
  if (result.data) {
    refresh();
    const outcome = syncRetryMessage(result.data);
    return { status: outcome.ok ? "sent" : "error", message: outcome.message };
  }
  return { status: "error", message: problemOf(result.response, result.error).message };
}
