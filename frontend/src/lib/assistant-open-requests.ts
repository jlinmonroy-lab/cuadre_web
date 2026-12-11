// Peticiones de «abre la ventana del asistente» desde fuera de ella (SPEC-W-021 D-07), como un almacén externo para `useSyncExternalStore`.
// Un evento de ventana se perdía si llegaba mientras la ventana (que se carga solo en el navegador) aún no escuchaba; con un contador, la ventana ve
// cualquier petición hecha antes o después de montarse. Vive en el módulo: se reinicia al recargar la página, igual que la ventana.
let requests = 0;
const listeners = new Set<() => void>();

export function requestOpen(): void {
  requests += 1;
  for (const listener of listeners) listener();
}

export function subscribeOpenRequests(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export const openRequests = (): number => requests;
export const noOpenRequests = (): number => 0; // en el servidor no hay ninguna
