// Lecturas del chat desde el navegador para la ventana flotante (SPEC-W-021 §5.1, D-03): `GET /asistente/conversaciones` y
// `GET /asistente/conversaciones/{id}`. Igual que el envío (`chat-handler.ts`): el navegador no tiene el JWT, la sesión se lee de las cookies en el
// servidor y Next no comprueba el origen de un Route Handler, así que se comprueba aquí. Nunca se reenvía el cuerpo de un error de la API.
//
// Sin alias ni `server-only`: las dependencias se inyectan para que lo ejecuten directamente los tests; los Route Handlers ponen las reales.
import { SESSION_EXPIRED, isUuid } from "./chat.ts";
import type { ChatHandlerDeps } from "./chat-handler.ts";
import { isSameOrigin, originHeaders } from "./same-origin.ts";

const NO_STORE = { "cache-control": "private, no-store" };

export const READ_FORBIDDEN = "Esta petición no se admite desde otro sitio.";
export const READ_NOT_FOUND = "No encontramos esa conversación.";
export const READ_UNAVAILABLE = "No hemos podido cargar tus conversaciones. Inténtalo de nuevo en unos minutos.";

function fail(status: number, code: string, message: string): Response {
  return Response.json({ code, message }, { status, headers: NO_STORE });
}

async function read(request: Request, deps: ChatHandlerDeps, path: string, missingIs404: boolean): Promise<Response> {
  if (!isSameOrigin(originHeaders(request.headers))) return fail(403, "forbidden", READ_FORBIDDEN);
  const token = await deps.token();
  if (!token) return fail(401, "session", SESSION_EXPIRED);

  let upstream: Response;
  try {
    upstream = await deps.fetch(`${deps.backend()}${path}`, {
      method: "GET",
      headers: { authorization: `Bearer ${token}`, accept: "application/json" },
      signal: request.signal,
      cache: "no-store",
      redirect: "manual",
    } as RequestInit);
  } catch {
    return fail(503, "unavailable", READ_UNAVAILABLE);
  }

  if (upstream.status === 200 && (upstream.headers.get("content-type") ?? "").toLowerCase().includes("json")) {
    let body: unknown;
    try {
      body = await upstream.json();
    } catch {
      return fail(503, "unavailable", READ_UNAVAILABLE);
    }
    if (typeof body === "object" && body !== null && !Array.isArray(body)) return Response.json(body, { status: 200, headers: NO_STORE });
    return fail(503, "unavailable", READ_UNAVAILABLE);
  }
  await upstream.body?.cancel().catch(() => undefined); // el cuerpo de un error no se lee ni se reenvía
  if (upstream.status === 401) return fail(401, "session", SESSION_EXPIRED);
  // La API no distingue «no existe» de «es de otra persona» (W-004): para el navegador las dos son 404.
  if (missingIs404 && upstream.status === 404) return fail(404, "not_found", READ_NOT_FOUND);
  return fail(503, "unavailable", READ_UNAVAILABLE);
}

export function handleListConversations(request: Request, deps: ChatHandlerDeps): Promise<Response> {
  return read(request, deps, "/api/chat/conversations", false);
}

export async function handleGetConversation(request: Request, id: string, deps: ChatHandlerDeps): Promise<Response> {
  if (!isSameOrigin(originHeaders(request.headers))) return fail(403, "forbidden", READ_FORBIDDEN);
  if (!isUuid(id)) return fail(404, "not_found", READ_NOT_FOUND); // ni se pregunta a la API
  return read(request, deps, `/api/chat/conversations/${id}`, true);
}
