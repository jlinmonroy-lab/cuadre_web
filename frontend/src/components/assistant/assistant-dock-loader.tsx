"use client";

import dynamic from "next/dynamic";

/**
 * La ventana del asistente solo se pinta en el navegador (SPEC-W-021 D-02): su estado sale de `sessionStorage` y de la dirección, que el servidor no
 * conoce. Así no hay desajuste de hidratación ni hace falta un efecto que lo corrija.
 */
export const AssistantDockLoader = dynamic(() => import("@/components/assistant/assistant-dock").then((module) => module.AssistantDock), { ssr: false });
