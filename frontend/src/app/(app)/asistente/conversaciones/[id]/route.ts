// GET /asistente/conversaciones/{id}: una conversación con sus mensajes para la ventana flotante (SPEC-W-021 §5.1, D-03).
import { sessionToken } from "@/lib/api-server";
import { handleGetConversation } from "@/lib/chat-read-handler";
import { apiBaseUrl } from "@/lib/env";

export async function GET(request: Request, context: RouteContext<"/asistente/conversaciones/[id]">) {
  const { id } = await context.params;
  return handleGetConversation(request, id, { token: sessionToken, backend: apiBaseUrl, fetch: (input, init) => fetch(input, init) });
}
