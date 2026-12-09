"use client";

import { useActionState, useRef } from "react";

import { Feedback } from "@/components/gestor/feedback";
import { TAG } from "@/components/scope-badge";
import { Button } from "@/components/ui/button";
import { initialFormState, type FormState } from "@/lib/form-state";
import { formatWhen } from "@/lib/gestor";
import { describeSync, type KbSync } from "@/lib/kb";
import { syncKnowledge } from "@/lib/kb-actions";

/**
 * Si el asistente tiene la última versión de la base de conocimiento: «Sincronizado» o «Pendiente de sincronizar», siempre escrito (el color solo refuerza).
 * Con «Pendiente» se ofrece «Reintentar», que es idempotente. Si el reintento sale bien el botón desaparece: el foco pasa entonces al estado, para no perderlo.
 */
export function SyncStatus({ sync }: { sync: KbSync }) {
  const line = describeSync(sync);
  const statusRef = useRef<HTMLParagraphElement>(null);
  const [state, action, pending] = useActionState(async (): Promise<FormState> => {
    const next = await syncKnowledge();
    if (next.status === "sent") statusRef.current?.focus();
    return next;
  }, initialFormState);

  return (
    <section aria-labelledby="sincronizacion" className="grid gap-2 rounded-panel border border-rule bg-sheet p-4">
      <h2 id="sincronizacion" className="text-lg">
        Sincronización con el asistente
      </h2>
      <p ref={statusRef} tabIndex={-1} className="flex flex-wrap items-center gap-x-2 gap-y-1 outline-none">
        <span className={`${TAG} ${line.synced ? "bg-status-ok-bg text-status-ok" : "bg-status-error-bg text-status-error"}`}>{line.label}</span>
        <span className="text-ink-soft [overflow-wrap:anywhere]">{line.detail}</span>
      </p>
      {sync.synced_at !== null ? <p className="text-[13px] text-ink-soft">Última sincronización correcta: {formatWhen(sync.synced_at)}</p> : null}
      {line.synced ? null : (
        <form action={action} className="flex flex-wrap items-center gap-3">
          <Button type="submit" variant="outline" disabled={pending}>
            {pending ? "Sincronizando…" : "Reintentar"}
          </Button>
        </form>
      )}
      <Feedback state={state} />
    </section>
  );
}
