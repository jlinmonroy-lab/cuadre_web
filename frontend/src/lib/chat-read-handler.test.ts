// Las lecturas de la ventana flotante (SPEC-W-021 §5.1, AC-09): origen, sesión, 404 sin distinguir lo ajeno y nunca el cuerpo de un error de la API.
import assert from "node:assert/strict";
import { test } from "node:test";

import type { ChatHandlerDeps } from "./chat-handler.ts";
import { READ_UNAVAILABLE, handleGetConversation, handleListConversations } from "./chat-read-handler.ts";

const TOKEN = "jwt-de-la-sesion-que-el-navegador-no-debe-ver";
const CONVERSATION = "0b0d0a2e-7a66-4c6f-9b0e-1d3a5c7e9f11";
const BACKEND = "http://127.0.0.1:8000";

function setup(upstream: () => Response | Promise<Response>, token: string | null = TOKEN) {
  const calls: { url: string; init: RequestInit }[] = [];
  const counts = { token: 0 };
  const deps: ChatHandlerDeps = {
    token: async () => {
      counts.token += 1;
      return token;
    },
    backend: () => BACKEND,
    fetch: async (url, init) => {
      calls.push({ url, init });
      return upstream();
    },
  };
  return { deps, calls, counts };
}

const get = (path: string, headers: Record<string, string> = { "sec-fetch-site": "same-origin" }) =>
  new Request(`http://localhost:3000${path}`, { headers: { host: "localhost:3000", ...headers } });

const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const LIST = { items: [{ id: CONVERSATION, title: "IVA de una factura a Alemania", updated_at: "2026-12-11T10:00:00Z" }] };
const DETAIL = { id: CONVERSATION, title: "IVA", messages: [] };

const both: [string, (deps: ChatHandlerDeps, headers?: Record<string, string>) => Promise<Response>][] = [
  ["la lista", (deps, headers) => handleListConversations(get("/asistente/conversaciones", headers), deps)],
  ["una conversación", (deps, headers) => handleGetConversation(get(`/asistente/conversaciones/${CONVERSATION}`, headers), CONVERSATION, deps)],
];

test("un origen ajeno recibe un 403 y no se mira la sesión ni se llama a la API", async () => {
  for (const [, call] of both) {
    for (const headers of [{ "sec-fetch-site": "cross-site" }, { "sec-fetch-site": "same-site" }, { origin: "https://otro.example" }, {}] as Record<string, string>[]) {
      const { deps, calls, counts } = setup(() => json(200, LIST));
      const response = await call(deps, headers);
      assert.equal(response.status, 403);
      assert.equal(((await response.json()) as { code: string }).code, "forbidden");
      assert.equal(calls.length, 0);
      assert.equal(counts.token, 0);
    }
  }
});

test("sin sesión es un 401 «session» y no se llama a la API", async () => {
  for (const [, call] of both) {
    const { deps, calls } = setup(() => json(200, LIST), null);
    const response = await call(deps);
    assert.equal(response.status, 401);
    assert.equal(((await response.json()) as { code: string }).code, "session");
    assert.equal(calls.length, 0);
  }
});

test("la lista y la conversación se leen de la API con el token y sin caché, y se devuelven tal cual", async () => {
  const list = setup(() => json(200, LIST));
  const listed = await handleListConversations(get("/asistente/conversaciones"), list.deps);
  assert.equal(listed.status, 200);
  assert.deepEqual(await listed.json(), LIST);
  assert.equal(list.calls[0]?.url, `${BACKEND}/api/chat/conversations`);
  assert.equal(new Headers(list.calls[0]?.init.headers).get("authorization"), `Bearer ${TOKEN}`);
  assert.equal(list.calls[0]?.init.cache, "no-store");
  assert.match(listed.headers.get("cache-control") ?? "", /no-store/);

  const one = setup(() => json(200, DETAIL));
  const opened = await handleGetConversation(get(`/asistente/conversaciones/${CONVERSATION}`), CONVERSATION, one.deps);
  assert.equal(opened.status, 200);
  assert.deepEqual(await opened.json(), DETAIL);
  assert.equal(one.calls[0]?.url, `${BACKEND}/api/chat/conversations/${CONVERSATION}`);
});

test("lo que la sesión nunca ve: el token no aparece en ninguna respuesta", async () => {
  for (const status of [200, 401, 404, 500]) {
    for (const [, call] of both) {
      const { deps } = setup(() => json(status, status === 200 ? LIST : { detail: "x" }));
      assert.ok(!(await (await call(deps)).text()).includes(TOKEN));
    }
  }
});

test("una conversación inexistente o ajena (404 de la API) es un 404 «not_found»; un id que no es un uuid ni pregunta", async () => {
  const missing = setup(() => json(404, { code: "not_found", detail: "conversación 123 de otra persona" }));
  const response = await handleGetConversation(get(`/asistente/conversaciones/${CONVERSATION}`), CONVERSATION, missing.deps);
  assert.equal(response.status, 404);
  const body = (await response.json()) as { code: string; message: string };
  assert.equal(body.code, "not_found");
  assert.ok(!body.message.includes("otra persona"));

  const bogus = setup(() => json(200, DETAIL));
  const invalid = await handleGetConversation(get("/asistente/conversaciones/../../api"), "../../api", bogus.deps);
  assert.equal(invalid.status, 404);
  assert.equal(bogus.calls.length, 0);
});

test("la API que rechaza el token es «session»; cualquier otro fallo es un 503 con texto fijo, sin el cuerpo de la API", async () => {
  for (const [, call] of both) {
    const rejected = setup(() => json(401, { detail: "token caducado en el servidor" }));
    const unauthorized = await call(rejected.deps);
    assert.equal(unauthorized.status, 401);
    assert.equal(((await unauthorized.json()) as { code: string }).code, "session");

    for (const upstream of [
      () => json(500, { detail: "traza interna: OperationalError de la base de datos" }),
      () => json(403, { detail: "forbidden: rol gestor" }),
      () => new Response("<html>proxy</html>", { status: 200, headers: { "content-type": "text/html" } }),
      () => json(200, ["no", "es", "un", "objeto"]),
      () => new Response("{roto", { status: 200, headers: { "content-type": "application/json" } }),
      () => Promise.reject(new Error("ECONNREFUSED 127.0.0.1:8000")),
    ]) {
      const { deps } = setup(upstream);
      const response = await call(deps);
      assert.equal(response.status, 503);
      const text = await response.text();
      assert.deepEqual(JSON.parse(text), { code: "unavailable", message: READ_UNAVAILABLE });
    }
  }
});

test("la lista no convierte un 404 de la API en «not_found»: es un fallo del servicio", async () => {
  const { deps } = setup(() => json(404, { detail: "ruta" }));
  const response = await handleListConversations(get("/asistente/conversaciones"), deps);
  assert.equal(response.status, 503);
});
