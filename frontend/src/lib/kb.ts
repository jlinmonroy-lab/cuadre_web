// Base de conocimiento del chatbot en la interfaz (SPEC-W-015 §5.6, hito 6). Puro: lo ejecutan directamente los tests.
//
// La interfaz MUESTRA lo que dice el servidor y no valida nada del documento: ni la longitud, ni la URL, ni la vigencia, ni qué campos exige cada tipo. Aquí
// solo se cruza texto con el cuerpo (vacío = `null`), se leen los parámetros de la dirección (entrada no confiable: lo desconocido se ignora) y se redactan
// frases con listas cerradas. Nada de lo que llega por la red se refleja sin pasar por una lista cerrada o por un formato.
import type { components } from "@/api/schema";
import { isUuid } from "./gestor.ts";
import type { Problem } from "./problems.ts";
import { KB_FIELDS } from "./problems.ts";

export type KbDocument = components["schemas"]["KbDocument"];
export type KbSummary = components["schemas"]["KbDocumentSummary"];
export type KbSync = components["schemas"]["KbSync"];
export type KbBody = components["schemas"]["KbDocumentInput"];
export type KbStatus = KbDocument["status"];
export type KbKind = KbDocument["kind"];

// --- Estados y tipos ------------------------------------------------------------------------------------------------------------

/** Las pestañas, en el orden de la pantalla. «Publicados» es lo que ve el asistente y la que se abre por defecto. */
export const KB_STATUSES = ["published", "draft", "retired"] as const;

export const KB_STATUS_LABEL: Record<KbStatus, string> = { published: "Publicado", draft: "Borrador", retired: "Retirado" };
export const KB_TAB_LABEL: Record<KbStatus, string> = { published: "Publicados", draft: "Borradores", retired: "Retirados" };

export function isKbStatus(value: unknown): value is KbStatus {
  return typeof value === "string" && (KB_STATUSES as readonly string[]).includes(value);
}

export const KB_KINDS: readonly { value: KbKind; label: string }[] = [
  { value: "app_help", label: "Ayuda de la app" },
  { value: "official", label: "Fuente oficial" },
];

export const KB_KIND_LABEL: Record<KbKind, string> = { app_help: "Ayuda de la app", official: "Fuente oficial" };

export const isKbKind = (value: unknown): value is KbKind => value === "app_help" || value === "official";

/** Solo la dirección de un documento es UUID; lo demás ni se envía a la API. */
export const isKbId = (value: unknown): value is string => isUuid(value);

// --- Dirección ------------------------------------------------------------------------------------------------------------------

type Params = Record<string, string | string[] | undefined>;

const firstOf = (value: string | string[] | undefined): string | undefined => (Array.isArray(value) ? value[0] : value);

/** La pestaña de `/admin/conocimiento?estado=`: una de la lista, o «Publicados». */
export function parseKbStatus(params: Params): KbStatus {
  const status = firstOf(params["estado"]);
  return isKbStatus(status) ? status : "published";
}

/** La dirección de la lista con esa pestaña. La de por defecto no lleva parámetro. */
export function kbListHref(status: KbStatus = "published"): string {
  return status === "published" ? "/admin/conocimiento" : `/admin/conocimiento?estado=${status}`;
}

export const kbDocumentHref = (id: string): string => `/admin/conocimiento/${id}`;

/**
 * Los avisos que una acción deja en la dirección para que los lea la pantalla siguiente (una redirección no lleva estado). Lista cerrada: la dirección es
 * entrada no confiable y ningún texto sale de ella.
 */
export const KB_NOTICES = new Map([
  ["creado", "Borrador creado."],
  ["version", "Nueva versión creada: es un borrador y todavía no está publicada."],
  ["descartado", "Borrador descartado."],
  ["publicado", "Documento publicado. El asistente ya tiene la última versión."],
  ["publicado-pendiente", "Documento publicado. El asistente todavía no tiene la última versión: mira el estado de la sincronización y reinténtalo."],
  ["retirado", "Documento retirado. El asistente ya no lo consulta."],
  ["retirado-pendiente", "Documento retirado. El asistente todavía no lo sabe: mira el estado de la sincronización y reinténtalo."],
]);

/** El texto del aviso de `?aviso=`, o nada si no es de la lista. */
export function parseKbNotice(params: Params): string | undefined {
  const key = firstOf(params["aviso"]);
  return key === undefined ? undefined : KB_NOTICES.get(key);
}

/** La dirección `path` (con o sin parámetros) con el aviso que debe leer la pantalla siguiente. */
export const kbNoticeHref = (path: string, notice: string): string => `${path}${path.includes("?") ? "&" : "?"}aviso=${notice}`;

// --- Formulario ↔ cuerpo --------------------------------------------------------------------------------------------------------

export type KbValues = Record<string, string>;
export type KbErrors = Record<string, string>;

/** Los campos que edita la persona, en el orden de la pantalla (el mismo en que el servidor enumera los errores). */
export const KB_FORM_FIELDS = KB_FIELDS;

/** El tipo con el que se abre un documento nuevo. */
export const NEW_KB_VALUES: KbValues = { kind: "app_help" };

type StoredDocument = { [K in (typeof KB_FORM_FIELDS)[number]]?: string | null };

/** Valores con los que se pinta el formulario: lo guardado. */
export function valuesFromDocument(document: StoredDocument): KbValues {
  const values: KbValues = {};
  for (const name of KB_FORM_FIELDS) values[name] = document[name] ?? "";
  return values;
}

/** Lee del `FormData` solo los campos conocidos (entrada no confiable: se ignora todo lo demás, también un `status` o un `document_key`). */
export function valuesFromKbForm(get: (name: string) => unknown): KbValues {
  const values: KbValues = {};
  for (const name of KB_FORM_FIELDS) {
    const value = get(name);
    values[name] = typeof value === "string" ? value : "";
  }
  return values;
}

/**
 * El texto con saltos de línea `\n`. Un formulario envía los de un `<textarea>` como `\r\n` y el servidor no admite `\r` (es un carácter de control): sin
 * esto, todo texto de más de una línea sería inválido sin que la persona viera por qué.
 */
export const normalizeNewlines = (text: string): string => text.replace(/\r\n?/g, "\n");

const orNull = (value: string | undefined): string | null => (value === undefined || value.trim() === "" ? null : value);

/**
 * El cuerpo de la API: vacío = `null`; el servidor dice qué falta y qué no vale. El texto no se recorta (la spec dice que el servidor tampoco lo hace) y el
 * resto de campos tampoco: el servidor recorta lo que le toca. `kind` solo se envía si es de la lista (si no, `null` y el servidor lo señala).
 */
export function toKbBody(values: KbValues): KbBody {
  const kind = values["kind"];
  const body = values["body"];
  return {
    kind: isKbKind(kind) ? kind : null,
    title: orNull(values["title"]),
    publisher: orNull(values["publisher"]),
    url: orNull(values["url"]),
    valid_as_of: orNull(values["valid_as_of"]),
    body: body === undefined ? null : orNull(normalizeNewlines(body)),
  };
}

/** De un `invalid_kb_document` a un error por campo (los textos son del servidor). `null` si el problema no es de campos. */
export function fieldErrorsFromKbProblem(problem: Problem): KbErrors | null {
  if (problem.code !== "invalid_kb_document" || !problem.kbFields) return null;
  const errors: KbErrors = {};
  for (const { field, message } of problem.kbFields) errors[field] ??= message;
  return errors;
}

/** El servidor decide qué campos exige cada tipo; aquí solo se decide cuáles se enseñan: el organismo y la URL son de las fuentes oficiales. */
export const asksForSource = (kind: string | undefined): boolean => kind === "official";

// --- La lista y la fuente -------------------------------------------------------------------------------------------------------

/** Lo máximo que devuelve la lista (D-15): las más recientes. Con tantas, algunas más antiguas pueden quedar fuera. */
export const KB_LIST_LIMIT = 200;

/**
 * La dirección de la fuente de un documento oficial como enlace, solo si es `https`: es texto escrito por el administrador y un enlace `javascript:` o
 * `data:` ejecutaría código. El servidor ya exige https; esto es la segunda barrera. Cualquier otra cosa se enseña como texto, sin enlace.
 */
export function safeSourceUrl(url: string | null | undefined): string | null {
  if (typeof url !== "string" || !/^https:\/\/\S+$/i.test(url)) return null;
  try {
    return new URL(url).protocol === "https:" ? url : null;
  } catch {
    return null;
  }
}

// --- Acciones sobre un documento ------------------------------------------------------------------------------------------------

export type KbAction = "discard" | "retire" | "new-version";

/** Qué acciones ofrece cada estado además de guardar el borrador (que es del formulario). El servidor vuelve a decidir (`kb_wrong_state`). */
export function kbActionsFor(status: KbStatus): KbAction[] {
  switch (status) {
    case "draft":
      return ["discard"];
    case "published":
      return ["new-version", "retire"];
    case "retired":
      return ["new-version"];
  }
}

/** Solo un borrador se edita: lo publicado y lo retirado no cambian (se crea una versión nueva). */
export const isEditable = (status: KbStatus): boolean => status === "draft";

// --- Sincronización con el asistente --------------------------------------------------------------------------------------------

// Son `Map` y no objetos: un código como «constructor» no puede resolver por la cadena de prototipos.
const SYNC_REASON = new Map([
  ["agents_unavailable", "el asistente no ha respondido"],
  ["agents_rejected", "el asistente ha rechazado la base de conocimiento"],
  ["agents_invalid_response", "el asistente ha respondido algo que no esperábamos"],
]);

export type SyncLine = { synced: boolean; label: string; detail: string };

/**
 * Cómo se enseña el estado de la sincronización: «Sincronizado» o «Pendiente de sincronizar» con el motivo, siempre en texto. El motivo solo sale de la lista
 * cerrada: un código desconocido se dice sin motivo. Una revisión pendiente sin error guardado (no se ha intentado todavía) también es «Pendiente».
 */
export function describeSync(sync: Pick<KbSync, "status" | "last_error_code" | "revision" | "synced_revision">): SyncLine {
  if (sync.status === "synced") {
    return { synced: true, label: "Sincronizado", detail: "El asistente tiene la última versión de la base de conocimiento." };
  }
  const reason = sync.last_error_code === null ? undefined : SYNC_REASON.get(sync.last_error_code);
  return {
    synced: false,
    label: "Pendiente de sincronizar",
    detail: reason === undefined ? "El asistente todavía no tiene la última versión." : `El asistente todavía no tiene la última versión: ${reason}.`,
  };
}

/** El aviso que sigue a publicar o retirar: la acción se hizo siempre; lo que cambia es si el asistente ya lo sabe. */
export function syncNoticeKey(action: "publish" | "retire", sync: Pick<KbSync, "status">): string {
  const base = action === "publish" ? "publicado" : "retirado";
  return sync.status === "synced" ? base : `${base}-pendiente`;
}

/** El resultado de «Reintentar»: lo que se dice, y si el estado ya es el bueno. */
export function syncRetryMessage(sync: Pick<KbSync, "status" | "last_error_code" | "revision" | "synced_revision">): { ok: boolean; message: string } {
  const line = describeSync(sync);
  return line.synced ? { ok: true, message: "Sincronizado con el asistente." } : { ok: false, message: `${line.label}. ${line.detail}` };
}
