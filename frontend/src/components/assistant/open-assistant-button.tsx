"use client";

import { OPEN_PARAM, OPEN_VALUE } from "@/lib/assistant-dock-state";
import { requestOpen } from "@/lib/assistant-open-requests";

/**
 * «Pregunta al asistente» de la portada: abre la ventana flotante (SPEC-W-021 D-07). Es un enlace a `/inicio?asistente=abierto`, que la ventana
 * entiende, para que funcione aunque se pulse antes de que la página esté hidratada. Con JavaScript no navega: pide que se abra, y la ventana lo ve
 * aunque aún se esté cargando.
 */
export function OpenAssistantButton() {
  return (
    <a
      href={`/inicio?${OPEN_PARAM}=${OPEN_VALUE}`}
      onClick={(event) => {
        event.preventDefault();
        requestOpen();
      }}
      className="font-semibold text-action underline underline-offset-2 hover:text-action-hover"
    >
      Pregunta al asistente
    </a>
  );
}
