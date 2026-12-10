import assert from "node:assert/strict";
import { test } from "node:test";
import {
  ACCOUNT_STATUSES,
  SEARCH_MAX,
  STATUS_LABEL,
  STATUS_TONE,
  accountsHref,
  describeAccountActivity,
  isAccountStatus,
  otherRoles,
  parseAccountsQuery,
  parseRoleChange,
  parseStatusChange,
  roleChangeNote,
  roleChangedMessage,
  statusChangedMessage,
  statusToggle,
  type AccountActivityEntry,
} from "./admin.ts";

const ID = "a1000000-0000-4000-8000-000000000002";

// --- Estados --------------------------------------------------------------------------------------------------------------------

test("los estados de cuenta son dos, con su texto y su tono", () => {
  assert.deepEqual([...ACCOUNT_STATUSES], ["active", "suspended"]);
  assert.equal(STATUS_LABEL.active, "Activa");
  assert.equal(STATUS_LABEL.suspended, "Suspendida");
  assert.equal(STATUS_TONE.active, "ok");
  assert.equal(STATUS_TONE.suspended, "closed");
});

test("isAccountStatus solo admite los dos estados, tal cual", () => {
  assert.equal(isAccountStatus("active"), true);
  assert.equal(isAccountStatus("suspended"), true);
  for (const value of ["Active", "deleted", "", "constructor", "__proto__", null, undefined, 1, ["active"]]) {
    assert.equal(isAccountStatus(value), false, String(value));
  }
});

// --- Filtros de la dirección ----------------------------------------------------------------------------------------------------

test("sin parámetros no hay filtros", () => {
  assert.deepEqual(parseAccountsQuery({}), {});
});

test("los parámetros válidos se leen tal cual", () => {
  const cursor = "eyJjIjoiMjAyNi0xMS0xN1QxMDozMDowNSswMDowMCIsImkiOiJhIn0";
  assert.deepEqual(parseAccountsQuery({ role: "gestor", status: "suspended", q: "ana", cursor, actividad: "120" }), {
    role: "gestor",
    status: "suspended",
    q: "ana",
    cursor,
    actividad: "120",
  });
});

test("un rol o un estado fuera de la lista se ignora", () => {
  for (const role of ["root", "ADMIN", "Gestor", "", " admin", "constructor", "__proto__", "admin,gestor"]) {
    assert.equal(parseAccountsQuery({ role }).role, undefined, role);
  }
  for (const status of ["deleted", "ACTIVE", "", "active ", "toString", "__proto__"]) {
    assert.equal(parseAccountsQuery({ status }).status, undefined, status);
  }
});

test("si un parámetro llega repetido se usa el primero", () => {
  assert.deepEqual(parseAccountsQuery({ role: ["gestor", "admin"], status: ["suspended", "bad"], q: ["a", "b"] }), {
    role: "gestor",
    status: "suspended",
    q: "a",
  });
  assert.deepEqual(parseAccountsQuery({ role: ["bad", "admin"] }), {}, "el primero manda, aunque no valga");
});

test("la búsqueda se recorta, no lleva caracteres de control y tiene tope", () => {
  assert.equal(parseAccountsQuery({ q: "  ana  " }).q, "ana");
  assert.equal(parseAccountsQuery({ q: "a\u0000b\u001fc\u007fd" }).q, "abcd");
  assert.equal(parseAccountsQuery({ q: "a\nb" }).q, "ab");
  assert.equal(parseAccountsQuery({ q: "   " }).q, undefined);
  assert.equal(parseAccountsQuery({ q: "\n\t" }).q, undefined);
  assert.equal(parseAccountsQuery({ q: "" }).q, undefined);
  assert.equal(parseAccountsQuery({ q: "x".repeat(SEARCH_MAX) }).q?.length, SEARCH_MAX);
  assert.equal(parseAccountsQuery({ q: "x".repeat(SEARCH_MAX + 50) }).q?.length, SEARCH_MAX);
  assert.equal(parseAccountsQuery({ q: "a".repeat(SEARCH_MAX - 1) + " b" }).q, "a".repeat(SEARCH_MAX - 1), "tras cortar no queda un espacio al final");
});

test("el tope de la búsqueda es el de la API (100) y los espacios del principio no gastan caracteres", () => {
  assert.equal(SEARCH_MAX, 100);
  assert.equal(parseAccountsQuery({ q: "  " + "a".repeat(100) }).q, "a".repeat(100));
});

test("los caracteres especiales de la búsqueda no se tocan: la API los trata como literales", () => {
  for (const q of ["%", "_", "a%b_c", "\\", "o'brien", '"x"', "ñandú"]) assert.equal(parseAccountsQuery({ q }).q, q, q);
});

test("el cursor de las cuentas solo se acepta con la forma base64url", () => {
  assert.equal(parseAccountsQuery({ cursor: "abc-DEF_123" }).cursor, "abc-DEF_123");
  assert.equal(parseAccountsQuery({ cursor: "a".repeat(200) }).cursor, "a".repeat(200));
  for (const cursor of ["", "a b", "a".repeat(201), "a+b", "a/b", "a=b", "ñ", "<x>", "a\nb"]) {
    assert.equal(parseAccountsQuery({ cursor }).cursor, undefined, JSON.stringify(cursor));
  }
});

test("el cursor de «Cambios recientes» es un entero", () => {
  assert.equal(parseAccountsQuery({ actividad: "7" }).actividad, "7");
  assert.equal(parseAccountsQuery({ actividad: "9".repeat(18) }).actividad, "9".repeat(18));
  for (const actividad of ["", "abc", "-5", "1.5", "9".repeat(19), " 7", "7 ", "0x10", "1e3"]) {
    assert.equal(parseAccountsQuery({ actividad }).actividad, undefined, actividad);
  }
});

// --- Direcciones ----------------------------------------------------------------------------------------------------------------

test("sin filtros la dirección es la de la pantalla", () => {
  assert.equal(accountsHref({}), "/admin/cuentas");
});

test("los parámetros salen siempre en el mismo orden y codificados", () => {
  assert.equal(
    accountsHref({ actividad: "5", cursor: "abc", q: "ana", status: "active", role: "gestor" }),
    "/admin/cuentas?role=gestor&status=active&q=ana&cursor=abc&actividad=5",
  );
  assert.equal(accountsHref({ q: "a&b=c d" }), "/admin/cuentas?q=a%26b%3Dc+d");
  assert.equal(accountsHref({ q: "100%_ñ" }), "/admin/cuentas?q=100%25_%C3%B1");
});

test("un cambio sustituye, y undefined, null o vacío quitan el parámetro", () => {
  const query = { role: "gestor", status: "active", q: "ana", cursor: "abc", actividad: "5" } as const;
  assert.equal(accountsHref(query, { cursor: "xyz" }), "/admin/cuentas?role=gestor&status=active&q=ana&cursor=xyz&actividad=5");
  assert.equal(accountsHref(query, { cursor: undefined }), "/admin/cuentas?role=gestor&status=active&q=ana&actividad=5");
  assert.equal(accountsHref(query, { cursor: null, actividad: "" }), "/admin/cuentas?role=gestor&status=active&q=ana");
  assert.equal(accountsHref({}, { actividad: "9" }), "/admin/cuentas?actividad=9");
});

test("la dirección no se deja alterar por lo que lleva dentro", () => {
  const href = accountsHref({ q: "&role=admin#x" });
  assert.equal(new URL(href, "http://x").searchParams.get("role"), null);
  assert.equal(new URL(href, "http://x").searchParams.get("q"), "&role=admin#x");
});

// --- Acciones -------------------------------------------------------------------------------------------------------------------

test("desde un rol se puede pasar a los otros dos, en el orden de la lista", () => {
  assert.deepEqual(otherRoles("usuario"), ["gestor", "admin"]);
  assert.deepEqual(otherRoles("gestor"), ["usuario", "admin"]);
  assert.deepEqual(otherRoles("admin"), ["usuario", "gestor"]);
});

test("un cambio de rol solo se envía con un UUID y un rol de la lista", () => {
  assert.deepEqual(parseRoleChange(ID, "gestor"), { id: ID, role: "gestor" });
  for (const id of ["", "no-es-uuid", ID.toUpperCase(), ID + "x", `${ID}/../x`, null, undefined, 7, {}]) {
    assert.equal(parseRoleChange(id, "gestor"), null, String(id));
  }
  for (const role of ["root", "", "Gestor", "constructor", null, undefined, 1, ["gestor"]]) {
    assert.equal(parseRoleChange(ID, role), null, String(role));
  }
});

test("un cambio de estado solo se envía con un UUID y un estado de la lista", () => {
  assert.deepEqual(parseStatusChange(ID, "suspended"), { id: ID, status: "suspended" });
  assert.deepEqual(parseStatusChange(ID, "active"), { id: ID, status: "active" });
  assert.equal(parseStatusChange("x", "active"), null);
  for (const status of ["deleted", "", "ACTIVE", null, undefined, 0]) assert.equal(parseStatusChange(ID, status), null, String(status));
});

test("suspender y reactivar dicen lo que van a hacer y llevan el correo", () => {
  const suspend = statusToggle("active", "ana@example.test");
  assert.deepEqual([suspend.target, suspend.button, suspend.confirm, suspend.done], ["suspended", "Suspender", "Sí, suspender", "Cuenta suspendida."]);
  assert.ok(suspend.prompt.includes("ana@example.test") && suspend.prompt.includes("Suspender"));
  const reactivate = statusToggle("suspended", "ana@example.test");
  assert.deepEqual([reactivate.target, reactivate.button, reactivate.confirm, reactivate.done], ["active", "Reactivar", "Sí, reactivar", "Cuenta reactivada."]);
  assert.ok(reactivate.prompt.includes("ana@example.test") && reactivate.prompt.includes("Reactivar"));
});

test("el mensaje de éxito del estado distingue suspender de reactivar", () => {
  assert.equal(statusChangedMessage("suspended"), "Cuenta suspendida.");
  assert.equal(statusChangedMessage("active"), "Cuenta reactivada.");
});

test("cada cambio de rol avisa de lo que supone", () => {
  assert.match(roleChangeNote("usuario", "admin"), /no ve datos financieros/);
  assert.match(roleChangeNote("gestor", "admin"), /no ve datos financieros/);
  assert.match(roleChangeNote("admin", "usuario"), /Deja de ser administrador/);
  assert.match(roleChangeNote("admin", "gestor"), /Deja de ser administrador/);
  assert.match(roleChangeNote("gestor", "usuario"), /Pierde el acceso de gestor/);
  assert.match(roleChangeNote("usuario", "gestor"), /aceptar invitaciones/);
});

test("el mensaje de éxito del rol usa el nombre del rol", () => {
  assert.equal(roleChangedMessage("gestor"), "Rol cambiado a gestor.");
  assert.equal(roleChangedMessage("admin"), "Rol cambiado a administrador.");
  assert.equal(roleChangedMessage("usuario"), "Rol cambiado a autónomo.");
});

// --- Cambios recientes ----------------------------------------------------------------------------------------------------------

const entry = (over: Partial<AccountActivityEntry> = {}): AccountActivityEntry => ({
  id: 1,
  occurred_at: "2026-11-17T10:30:00Z",
  action: "account.role_changed",
  actor_email: "adan@example.test",
  actor_role: "admin",
  target_email: "ana@example.test",
  entity_type: "profile",
  entity_id: ID,
  metadata: { from: "usuario", to: "gestor" },
  ...over,
});

test("un cambio de rol dice quién, a quién y de qué a qué", () => {
  assert.equal(describeAccountActivity(entry()).text, "adan@example.test cambió el rol de ana@example.test: Autónomo → Gestor");
  assert.equal(
    describeAccountActivity(entry({ metadata: { from: "gestor", to: "admin" } })).text,
    "adan@example.test cambió el rol de ana@example.test: Gestor → Administrador",
  );
});

test("un rol que no es de la lista no se refleja", () => {
  for (const metadata of [{ from: "root", to: "gestor" }, { from: "usuario", to: "<script>x</script>" }, { from: 1, to: null }, {}, { from: "__proto__", to: "constructor" }]) {
    const { text } = describeAccountActivity(entry({ metadata }));
    assert.equal(text, "adan@example.test cambió el rol de ana@example.test");
  }
});

test("suspender y reactivar se distinguen por el estado al que pasa", () => {
  const status = (to: unknown) => describeAccountActivity(entry({ action: "account.status_changed", metadata: { from: "x", to } })).text;
  assert.equal(status("suspended"), "adan@example.test suspendió la cuenta de ana@example.test");
  assert.equal(status("active"), "adan@example.test reactivó la cuenta de ana@example.test");
  assert.equal(status("borrada"), "adan@example.test cambió el estado de la cuenta de ana@example.test");
  assert.equal(status(undefined), "adan@example.test cambió el estado de la cuenta de ana@example.test");
});

test("el alta de una cuenta no tiene actor", () => {
  const created = describeAccountActivity(entry({ action: "account.created", actor_email: null, actor_role: null, metadata: {} }));
  assert.equal(created.text, "Se creó la cuenta de ana@example.test");
});

test("sin correo del actor o de la cuenta se usan palabras genéricas", () => {
  assert.equal(describeAccountActivity(entry({ actor_email: null, target_email: null })).text, "Un administrador cambió el rol de una cuenta: Autónomo → Gestor");
});

test("la base de conocimiento: cada acción tiene su frase y el texto de un documento nunca aparece", () => {
  const kb = (action: string, metadata: AccountActivityEntry["metadata"] = {}) => describeAccountActivity(entry({ action, target_email: null, metadata })).text;
  assert.equal(kb("kb.document_saved"), "adan@example.test guardó un documento de la base de conocimiento");
  assert.equal(kb("kb.document_published"), "adan@example.test publicó un documento de la base de conocimiento");
  assert.equal(kb("kb.document_retired"), "adan@example.test retiró un documento de la base de conocimiento");
  assert.equal(kb("kb.document_discarded"), "adan@example.test descartó un borrador de la base de conocimiento");
  assert.equal(kb("kb.synced", { ok: true }), "adan@example.test sincronizó la base de conocimiento con el asistente");
  assert.equal(kb("kb.synced", { ok: false, error_code: "agents_unavailable" }), "adan@example.test intentó sincronizar la base de conocimiento con el asistente y no se pudo");
  assert.equal(kb("kb.synced", { ok: "true" }), "adan@example.test intentó sincronizar la base de conocimiento con el asistente y no se pudo", "solo un booleano verdadero cuenta");
});

test("una acción desconocida no se refleja ni se resuelve por la cadena de prototipos", () => {
  for (const action of ["constructor", "__proto__", "toString", "hasOwnProperty", "<img src=x onerror=alert(1)>", "kb.document_inventado", "account.deleted", ""]) {
    assert.equal(describeAccountActivity(entry({ action })).text, "Actividad en las cuentas", action);
  }
});
