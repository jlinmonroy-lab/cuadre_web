import type { components } from "@/api/schema";
import { cn } from "@/lib/utils";

export type ConversationSummary = components["schemas"]["ConversationSummary"];

const WHEN = new Intl.DateTimeFormat("es-ES", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "Europe/Madrid" });

/**
 * Las conversaciones de la persona dentro de la ventana flotante (SPEC-W-021 D-05), por última actividad. Cada una se abre con un botón: la ventana
 * no navega. El título es texto plano (los primeros 60 caracteres de su primera pregunta).
 */
export function ConversationMenu({
  conversations,
  currentId,
  onOpen,
}: {
  conversations: ConversationSummary[];
  currentId: string | null;
  onOpen: (id: string) => void;
}) {
  if (conversations.length === 0) {
    return <p className="px-1 text-sm text-ink-soft">Aún no has preguntado nada. Tus conversaciones aparecerán aquí.</p>;
  }
  return (
    <ul aria-label="Tus conversaciones" className="m-0 grid list-none gap-1 p-0">
      {conversations.map((conversation) => {
        const current = conversation.id === currentId;
        return (
          <li key={conversation.id}>
            <button
              type="button"
              onClick={() => onOpen(conversation.id)}
              aria-current={current ? "true" : undefined}
              className={cn(
                "grid w-full gap-0.5 rounded-md border px-3 py-2 text-left text-sm hover:bg-action-soft focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                current ? "border-action bg-action-soft" : "border-transparent",
              )}
            >
              <span className="font-semibold [overflow-wrap:anywhere]">{conversation.title}</span>
              <span className="text-[13px] text-ink-soft">{WHEN.format(new Date(conversation.last_message_at))}</span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
