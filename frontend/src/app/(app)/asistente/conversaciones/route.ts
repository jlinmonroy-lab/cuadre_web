// GET /asistente/conversaciones: la lista de conversaciones para la ventana flotante del asistente (SPEC-W-021 §5.1, D-03).
// El navegador no tiene el JWT; la sesión se lee de las cookies. Sin `dynamic` ni `runtime`: con `cacheComponents` no se admiten.
import { sessionToken } from "@/lib/api-server";
import { handleListConversations } from "@/lib/chat-read-handler";
import { apiBaseUrl } from "@/lib/env";

export async function GET(request: Request) {
  return handleListConversations(request, { token: sessionToken, backend: apiBaseUrl, fetch: (input, init) => fetch(input, init) });
}
