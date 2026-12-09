"use client";

import { useActionState, useEffect, useRef, useState, type KeyboardEvent } from "react";

import { Feedback } from "@/components/gestor/feedback";
import { Button } from "@/components/ui/button";
import { initialFormState, type FormState } from "@/lib/form-state";
import { kbActionsFor, type KbAction, type KbStatus } from "@/lib/kb";
import { createKbVersion, discardKbDraft, retireKbDocument } from "@/lib/kb-actions";

type Run = (id: string) => Promise<FormState>;

const RUN: Record<KbAction, Run> = { discard: discardKbDraft, retire: retireKbDocument, "new-version": createKbVersion };

const COPY: Record<KbAction, { button: string; prompt?: string; confirm?: string; busy: string }> = {
  discard: {
    button: "Descartar borrador",
    prompt: "¿Descartar este borrador? Se borra y no se puede recuperar.",
    confirm: "Sí, descartar",
    busy: "Descartando…",
  },
  retire: {
    button: "Retirar",
    prompt: "¿Retirar este documento? El asistente dejará de consultarlo cuando se sincronice.",
    confirm: "Sí, retirar",
    busy: "Retirando…",
  },
  "new-version": { button: "Nueva versión", busy: "Creando…" },
};

/**
 * Una acción sobre un documento. Descartar y retirar piden confirmación en la misma página (sin diálogos del navegador), con el foco en «Confirmar»; «Cancelar» o
 * `Escape` la cierran y devuelven el foco al botón de origen, y mientras la petición está en curso (retirar espera al asistente) no cierran nada. «Nueva versión» no
 * destruye nada: se hace directa. Si sale bien, la acción redirige a otra pantalla; aquí solo llega un error, que se dice debajo.
 */
function DocumentAction({ id, action }: { id: string; action: KbAction }) {
  const copy = COPY[action];
  const needsConfirm = copy.prompt !== undefined;
  const [confirming, setConfirming] = useState(false);
  const origin = useRef<HTMLButtonElement>(null);
  const confirmButton = useRef<HTMLButtonElement>(null);
  // El botón de origen no está montado mientras se confirma: el foco se le devuelve cuando vuelve a pintarse, no al pedir cancelar.
  const refocus = useRef(false);

  const [feedback, setFeedback] = useState<FormState>(initialFormState);
  const [, run, pending] = useActionState(async (): Promise<FormState> => {
    const next = await RUN[action](id);
    setFeedback(next);
    return next;
  }, initialFormState);

  useEffect(() => {
    if (confirming) confirmButton.current?.focus();
    else if (refocus.current) {
      origin.current?.focus();
      refocus.current = false;
    }
  }, [confirming]);

  const cancel = () => {
    refocus.current = true;
    setConfirming(false);
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === "Escape" && !pending) cancel();
  };

  return (
    <div className="grid gap-2">
      {confirming ? (
        <form action={run} role="group" aria-label={copy.button} onKeyDown={onKeyDown} className="grid gap-2 rounded-md border border-status-error bg-status-error-bg p-3">
          <p className="text-[14px] font-semibold text-status-error [overflow-wrap:anywhere]">{copy.prompt}</p>
          <div className="flex flex-wrap gap-2">
            <Button ref={confirmButton} type="submit" variant="destructive" size="sm" disabled={pending}>
              {pending ? copy.busy : copy.confirm}
            </Button>
            <Button type="button" variant="outline" size="sm" onClick={cancel} disabled={pending}>
              Cancelar
            </Button>
          </div>
        </form>
      ) : needsConfirm ? (
        <div>
          <Button ref={origin} type="button" variant="outline" onClick={() => setConfirming(true)}>
            {copy.button}
          </Button>
        </div>
      ) : (
        <form action={run}>
          <Button type="submit" variant="outline" disabled={pending}>
            {pending ? copy.busy : copy.button}
          </Button>
        </form>
      )}
      <Feedback state={feedback} />
    </div>
  );
}

/** Las acciones que ofrece un documento según su estado (el servidor vuelve a decidir: `kb_wrong_state`). Guardar el borrador es del formulario. */
export function KbDocumentActions({ id, status }: { id: string; status: KbStatus }) {
  const actions = kbActionsFor(status);
  if (actions.length === 0) return null;
  return (
    <div className="flex flex-wrap items-start gap-3">
      {actions.map((action) => (
        <DocumentAction key={action} id={id} action={action} />
      ))}
    </div>
  );
}
