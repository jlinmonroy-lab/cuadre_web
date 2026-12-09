import assert from "node:assert/strict";
import { test } from "node:test";
import {
  KB_KINDS,
  KB_KIND_LABEL,
  KB_LIST_LIMIT,
  KB_NOTICES,
  KB_STATUSES,
  KB_STATUS_LABEL,
  KB_TAB_LABEL,
  NEW_KB_VALUES,
  asksForSource,
  describeSync,
  fieldErrorsFromKbProblem,
  isEditable,
  isKbId,
  isKbKind,
  isKbStatus,
  kbActionsFor,
  kbDocumentHref,
  kbListHref,
  kbNoticeHref,
  normalizeNewlines,
  parseKbNotice,
  parseKbStatus,
  safeSourceUrl,
  syncNoticeKey,
  syncRetryMessage,
  toKbBody,
  valuesFromDocument,
  valuesFromKbForm,
} from "./kb.ts";
import { describeProblem } from "./problems.ts";

const ID = "a1000000-0000-4000-8000-000000000002";

// --- Estados y tipos ------------------------------------------------------------------------------------------------------------

test("las pestañas son tres, en este orden, con su texto; «Publicados» es la primera", () => {
  assert.deepEqual([...KB_STATUSES], ["published", "draft", "retired"]);
  assert.deepEqual(KB_STATUS_LABEL, { published: "Publicado", draft: "Borrador", retired: "Retirado" });
  assert.deepEqual(KB_TAB_LABEL, { published: "Publicados", draft: "Borradores", retired: "Retirados" });
});

test("isKbStatus y isKbKind solo admiten la lista, tal cual", () => {
  for (const value of ["published", "draft", "retired"]) assert.equal(isKbStatus(value), true, value);
  for (const value of ["Published", "deleted", "", "constructor", "__proto__", null, undefined, 1, ["draft"]]) assert.equal(isKbStatus(value), false, String(value));
  assert.equal(isKbKind("app_help"), true);
  assert.equal(isKbKind("official"), true);
  for (const value of ["Official", "help", "", "constructor", null, undefined, 1]) assert.equal(isKbKind(value), false, String(value));
});

test("los tipos son dos, con su texto", () => {
  assert.deepEqual(KB_KINDS.map((k) => k.value), ["app_help", "official"]);
  assert.equal(KB_KIND_LABEL.app_help, "Ayuda de la app");
  assert.equal(KB_KIND_LABEL.official, "Fuente oficial");
  assert.deepEqual(NEW_KB_VALUES, { kind: "app_help" });
});

test("un id de documento solo se acepta si es un UUID", () => {
  assert.equal(isKbId(ID), true);
  for (const value of ["", "abc", `${ID}x`, `../${ID}`, null, undefined, 7]) assert.equal(isKbId(value), false, String(value));
});

// --- Dirección ------------------------------------------------------------------------------------------------------------------

test("la pestaña por defecto es «Publicados» y lo desconocido se ignora", () => {
  assert.equal(parseKbStatus({}), "published");
  assert.equal(parseKbStatus({ estado: "draft" }), "draft");
  assert.equal(parseKbStatus({ estado: "retired" }), "retired");
  for (const estado of ["borrador", "DRAFT", "", " draft", "constructor", "__proto__", "draft,retired"]) assert.equal(parseKbStatus({ estado }), "published", estado);
});

test("si el parámetro llega repetido se usa el primero", () => {
  assert.equal(parseKbStatus({ estado: ["retired", "draft"] }), "retired");
  assert.equal(parseKbStatus({ estado: ["bad", "draft"] }), "published", "el primero manda, aunque no valga");
});

test("las direcciones de la lista y del documento", () => {
  assert.equal(kbListHref(), "/admin/conocimiento");
  assert.equal(kbListHref("published"), "/admin/conocimiento");
  assert.equal(kbListHref("draft"), "/admin/conocimiento?estado=draft");
  assert.equal(kbListHref("retired"), "/admin/conocimiento?estado=retired");
  assert.equal(kbDocumentHref(ID), `/admin/conocimiento/${ID}`);
});

test("el aviso solo sale de la lista cerrada, y nunca de un nombre del prototipo", () => {
  for (const key of ["creado", "version", "descartado", "publicado", "publicado-pendiente", "retirado", "retirado-pendiente"]) {
    assert.ok(parseKbNotice({ aviso: key }), key);
  }
  for (const key of ["", "otro", "constructor", "__proto__", "toString", "<script>", "creado ", "CREADO"]) assert.equal(parseKbNotice({ aviso: key }), undefined, key);
  assert.equal(parseKbNotice({}), undefined);
  assert.equal(parseKbNotice({ aviso: ["creado", "retirado"] }), KB_NOTICES.get("creado"), "si llega repetido se usa el primero");
});

test("los avisos dicen lo que pasó: publicar y retirar distinguen si el asistente ya lo sabe", () => {
  assert.equal(KB_NOTICES.get("creado"), "Borrador creado.");
  assert.equal(KB_NOTICES.get("descartado"), "Borrador descartado.");
  assert.match(KB_NOTICES.get("publicado") ?? "", /ya tiene la última versión/);
  assert.match(KB_NOTICES.get("publicado-pendiente") ?? "", /todavía no tiene la última versión/);
  assert.match(KB_NOTICES.get("retirado") ?? "", /ya no lo consulta/);
  assert.match(KB_NOTICES.get("retirado-pendiente") ?? "", /todavía no lo sabe/);
  assert.match(KB_NOTICES.get("version") ?? "", /todavía no está publicada/);
});

test("el aviso se añade a la dirección, con o sin parámetros", () => {
  assert.equal(kbNoticeHref("/admin/conocimiento/x", "creado"), "/admin/conocimiento/x?aviso=creado");
  assert.equal(kbNoticeHref(kbListHref("draft"), "descartado"), "/admin/conocimiento?estado=draft&aviso=descartado");
});

// --- Formulario ↔ cuerpo --------------------------------------------------------------------------------------------------------

test("los valores del formulario son lo guardado, con vacío por null", () => {
  assert.deepEqual(valuesFromDocument({ kind: "official", title: "IVA", publisher: null, url: null, valid_as_of: undefined, body: "Texto" }), {
    kind: "official",
    title: "IVA",
    publisher: "",
    url: "",
    valid_as_of: "",
    body: "Texto",
  });
});

test("del FormData solo se leen los campos conocidos, y lo que no es texto cuenta como vacío", () => {
  const form = new Map<string, unknown>([
    ["kind", "official"],
    ["title", "T"],
    ["body", "B"],
    ["status", "published"],
    ["document_key", ID],
    ["url", new Blob(["x"])],
  ]);
  assert.deepEqual(valuesFromKbForm((name) => form.get(name)), { kind: "official", title: "T", publisher: "", url: "", valid_as_of: "", body: "B" });
  assert.deepEqual(Object.keys(valuesFromKbForm(() => null)), ["kind", "title", "publisher", "url", "valid_as_of", "body"]);
});

test("los saltos de línea de un textarea (CRLF) llegan como LF: el servidor no admite el retorno de carro", () => {
  assert.equal(normalizeNewlines("a\r\nb\r\n\r\nc"), "a\nb\n\nc");
  assert.equal(normalizeNewlines("a\rb"), "a\nb");
  assert.equal(normalizeNewlines("a\nb"), "a\nb");
  assert.equal(normalizeNewlines("a\tb"), "a\tb");
  assert.equal(toKbBody({ kind: "app_help", title: "T", body: "uno\r\ndos" }).body, "uno\ndos");
});

test("el cuerpo de la API: vacío es null, y el servidor es quien dice qué falta", () => {
  assert.deepEqual(toKbBody({}), { kind: null, title: null, publisher: null, url: null, valid_as_of: null, body: null });
  assert.deepEqual(toKbBody({ kind: "", title: "", publisher: "", url: "", valid_as_of: "", body: "" }), {
    kind: null,
    title: null,
    publisher: null,
    url: null,
    valid_as_of: null,
    body: null,
  });
  assert.deepEqual(toKbBody({ kind: "official", title: "IVA", publisher: "AEAT", url: "https://www.boe.es/x", valid_as_of: "2026-10-01", body: "Texto" }), {
    kind: "official",
    title: "IVA",
    publisher: "AEAT",
    url: "https://www.boe.es/x",
    valid_as_of: "2026-10-01",
    body: "Texto",
  });
});

test("un campo en blanco cuenta como vacío, y lo escrito no se recorta ni se toca", () => {
  const body = toKbBody({ kind: "app_help", title: "   ", publisher: "\t", body: "\n  \n" });
  assert.equal(body.title, null);
  assert.equal(body.publisher, null);
  assert.equal(body.body, null);
  assert.equal(toKbBody({ title: "  IVA  ", body: "  texto  \n" }).title, "  IVA  ", "el servidor recorta el título");
  assert.equal(toKbBody({ body: "  texto  \n" }).body, "  texto  \n", "el texto no se recorta");
});

test("un tipo que no es de la lista no se envía, y el cuerpo nunca lleva campos de más", () => {
  assert.equal(toKbBody({ kind: "root" }).kind, null);
  assert.equal(toKbBody({ kind: "OFFICIAL" }).kind, null);
  const body = toKbBody({ kind: "app_help", title: "T", status: "published", document_key: ID, body: "B" });
  assert.deepEqual(Object.keys(body).sort(), ["body", "kind", "publisher", "title", "url", "valid_as_of"]);
});

test("invalid_kb_document da un error por campo, con todos a la vez y el primer texto de cada uno", () => {
  const problem = describeProblem({
    status: 422,
    body: {
      code: "invalid_kb_document",
      detail: "Revisa los datos del documento.",
      fields: [
        { field: "title", message: "El título es obligatorio." },
        { field: "url", message: "La URL debe empezar por https." },
        { field: "title", message: "Otro texto." },
      ],
    },
  });
  assert.deepEqual(fieldErrorsFromKbProblem(problem), { title: "El título es obligatorio.", url: "La URL debe empezar por https." });
});

test("un problema que no es de campos no da errores de campo", () => {
  assert.equal(fieldErrorsFromKbProblem(describeProblem({ status: 409, body: { code: "kb_wrong_state", detail: "Ya no es un borrador." } })), null);
  assert.equal(fieldErrorsFromKbProblem(describeProblem({ status: 422, body: { code: "invalid_kb_document", detail: "x" } })), null, "sin `fields`");
  assert.equal(fieldErrorsFromKbProblem(describeProblem({ status: 422, body: { code: "kb_limit_reached", detail: "Tope." } })), null);
});

test("el organismo y la URL se piden solo para las fuentes oficiales", () => {
  assert.equal(asksForSource("official"), true);
  for (const kind of ["app_help", "", undefined, "Official"]) assert.equal(asksForSource(kind), false, String(kind));
});

// --- Acciones -------------------------------------------------------------------------------------------------------------------

test("cada estado ofrece sus acciones, y solo un borrador se edita", () => {
  assert.deepEqual(kbActionsFor("draft"), ["discard"]);
  assert.deepEqual(kbActionsFor("published"), ["new-version", "retire"]);
  assert.deepEqual(kbActionsFor("retired"), ["new-version"]);
  assert.equal(isEditable("draft"), true);
  assert.equal(isEditable("published"), false);
  assert.equal(isEditable("retired"), false);
});

test("la lista enseña como mucho 200 documentos", () => {
  assert.equal(KB_LIST_LIMIT, 200);
});

// --- Sincronización -------------------------------------------------------------------------------------------------------------

const synced = { status: "synced", last_error_code: null, revision: 3, synced_revision: 3 } as const;
const pending = (code: string | null) => ({ status: "pending", last_error_code: code, revision: 4, synced_revision: 3 }) as never;

test("sincronizado se dice en texto y sin motivo", () => {
  const line = describeSync(synced);
  assert.equal(line.synced, true);
  assert.equal(line.label, "Sincronizado");
  assert.match(line.detail, /tiene la última versión/);
});

test("pendiente dice por qué, con el motivo de la lista cerrada", () => {
  const line = (code: string | null) => describeSync(pending(code));
  assert.equal(line("agents_unavailable").label, "Pendiente de sincronizar");
  assert.equal(line("agents_unavailable").synced, false);
  assert.match(line("agents_unavailable").detail, /el asistente no ha respondido\.$/);
  assert.match(line("agents_rejected").detail, /el asistente ha rechazado la base de conocimiento\.$/);
  assert.match(line("agents_invalid_response").detail, /el asistente ha respondido algo que no esperábamos\.$/);
});

test("pendiente sin motivo, o con un código que no es de la lista, no inventa ninguno ni resuelve por el prototipo", () => {
  for (const code of [null, "otro", "constructor", "__proto__", "<b>x</b>"]) {
    const line = describeSync(pending(code));
    assert.equal(line.detail, "El asistente todavía no tiene la última versión.", String(code));
  }
});

test("tras publicar o retirar, el aviso depende de si el asistente ya lo sabe", () => {
  assert.equal(syncNoticeKey("publish", { status: "synced" }), "publicado");
  assert.equal(syncNoticeKey("publish", { status: "pending" }), "publicado-pendiente");
  assert.equal(syncNoticeKey("retire", { status: "synced" }), "retirado");
  assert.equal(syncNoticeKey("retire", { status: "pending" }), "retirado-pendiente");
  for (const action of ["publish", "retire"] as const) for (const status of ["synced", "pending"] as const) assert.ok(KB_NOTICES.has(syncNoticeKey(action, { status })));
});

test("el resultado de «Reintentar» dice si ya está al día", () => {
  assert.deepEqual(syncRetryMessage(synced), { ok: true, message: "Sincronizado con el asistente." });
  const again = syncRetryMessage(pending("agents_unavailable"));
  assert.equal(again.ok, false);
  assert.match(again.message, /^Pendiente de sincronizar\. .*el asistente no ha respondido\.$/);
});

// --- La fuente ------------------------------------------------------------------------------------------------------------------

test("la fuente solo es un enlace si es https", () => {
  assert.equal(safeSourceUrl("https://www.boe.es/buscar/act.php?id=BOE-A-1992-28740"), "https://www.boe.es/buscar/act.php?id=BOE-A-1992-28740");
  assert.equal(safeSourceUrl("HTTPS://sede.agenciatributaria.gob.es/"), "HTTPS://sede.agenciatributaria.gob.es/");
  for (const url of [
    "http://www.boe.es/x",
    "javascript:alert(1)",
    "JavaScript:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "//www.boe.es/x",
    "https://",
    "https://con espacio.es",
    "https://www.boe.es/ruta con espacio",
    " https://www.boe.es/x",
    "https://:80/x",
    "https://www.boe.es:99999/ley",
    "",
    null,
    undefined,
  ]) {
    assert.equal(safeSourceUrl(url), null, String(url));
  }
});
