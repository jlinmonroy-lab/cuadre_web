"use client";

import { MessageCircle, Minus, Plus } from "lucide-react";
import { useCallback, useEffect, useId, useRef, useState, useSyncExternalStore } from "react";

import type { components } from "@/api/schema";
import { Assistant } from "@/components/assistant/assistant";
import { ConversationMenu, type ConversationSummary } from "@/components/assistant/conversation-menu";
import { DeleteConversation } from "@/components/assistant/delete-conversation";
import { Button } from "@/components/ui/button";
import { CLOSED, DOCK_KEY, consumeOpenParam, parseDockState, serializeDockState, type DockState } from "@/lib/assistant-dock-state";
import { noOpenRequests, openRequests, subscribeOpenRequests } from "@/lib/assistant-open-requests";
import { SESSION_EXPIRED, fromApi, type ThreadMessage } from "@/lib/chat";
import { cn } from "@/lib/utils";

type ConversationDetail = components["schemas"]["ConversationDetail"];
type Loaded = { id: string; messages: ThreadMessage[] };
type Read<T> = { ok: true; data: T } | { ok: false; status: number; message: string };

const LOAD_FAILED = "No hemos podido cargar tus conversaciones. Inténtalo de nuevo en unos minutos.";
const NOT_FOUND = "No encontramos esa conversación. Puedes empezar una nueva o abrir otra de la lista.";

/** GET a una lectura de la ventana (SPEC-W-021 §5.1). Una redirección (el proxy de sesión manda a /login) o algo que no es JSON es «sesión caducada». */
async function read<T>(url: string): Promise<Read<T>> {
  let response: Response;
  try {
    response = await fetch(url, { headers: { accept: "application/json" }, cache: "no-store" });
  } catch {
    return { ok: false, status: 0, message: LOAD_FAILED };
  }
  if (response.redirected || !(response.headers.get("content-type") ?? "").includes("json")) {
    return { ok: false, status: 401, message: SESSION_EXPIRED };
  }
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    return { ok: false, status: response.status, message: LOAD_FAILED };
  }
  if (response.ok) return { ok: true, data: body as T };
  const message = typeof body === "object" && body !== null ? (body as Record<string, unknown>)["message"] : null;
  return { ok: false, status: response.status, message: typeof message === "string" && message.length <= 300 ? message : LOAD_FAILED };
}

function loadState(): DockState {
  try {
    return parseDockState(window.sessionStorage.getItem(DOCK_KEY));
  } catch {
    return CLOSED; // sin almacenamiento (modo privado estricto): minimizada y sin recordar nada
  }
}

/** Lo guardado en esta pestaña y `?asistente=abierto` (D-02, D-07). Solo en el navegador: la ventana no se pinta en el servidor (`AssistantDockLoader`). */
function initialState(): { state: DockState; cleaned: string | null } {
  const saved = loadState();
  const { open, cleaned } = consumeOpenParam(window.location.href);
  return { state: { ...saved, open: saved.open || open }, cleaned };
}

/**
 * El asistente en una ventana flotante abajo a la derecha, en todos los apartados del `usuario` (SPEC-W-021). Vive en el layout de la app, que no se
 * vuelve a montar al navegar: la conversación y la respuesta que esté llegando sobreviven al cambio de apartado y a minimizar (D-01, D-06). El hilo
 * (`Assistant`) se queda montado aunque la ventana esté minimizada o enseñe la lista: solo se oculta.
 */
export function AssistantDock() {
  const panelId = useId();
  const [initial] = useState(initialState);
  const [state, setState] = useState<DockState>(initial.state);
  const [generation, setGeneration] = useState(0); // cambia al abrir otra conversación o empezar una nueva: vuelve a montar el hilo
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [loading, setLoading] = useState(initial.state.conversationId !== null);
  const [view, setView] = useState<"thread" | "list">("thread");
  const [conversations, setConversations] = useState<ConversationSummary[] | null>(null);
  const [listError, setListError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const launcher = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLElement>(null);
  const focusNext = useRef<"field" | "launcher" | null>(null);
  const wasOpen = useRef(initial.state.open);

  // «Pregunta al asistente» (D-07): una petición nueva, hecha antes o después de montar la ventana, la abre. Se ajusta el estado durante el render
  // (el patrón de React para «cuando cambia un dato externo»), sin efecto.
  const requests = useSyncExternalStore(subscribeOpenRequests, openRequests, noOpenRequests);
  const [handledRequests, setHandledRequests] = useState(0);
  if (requests !== handledRequests) {
    setHandledRequests(requests);
    if (!state.open) setState({ ...state, open: true });
  }

  const applyList = useCallback((result: Read<{ items: ConversationSummary[] }>) => {
    if (result.ok && Array.isArray(result.data.items)) {
      setConversations(result.data.items);
      setListError(null);
    } else setListError(result.ok ? LOAD_FAILED : result.message);
  }, []);
  const loadList = useCallback(() => read<{ items: ConversationSummary[] }>("/asistente/conversaciones").then(applyList), [applyList]);

  const startNew = useCallback(() => {
    setLoaded(null);
    setGeneration((current) => current + 1);
    setState((current) => ({ ...current, conversationId: null }));
    setView("thread");
    setNotice(null);
    focusNext.current = "field";
  }, []);

  const applyConversation = useCallback(
    (id: string, result: Read<ConversationDetail>, restoring: boolean) => {
      setLoading(false);
      if (result.ok) {
        setLoaded({ id, messages: result.data.messages.map(fromApi) });
        setGeneration((current) => current + 1);
        setState((current) => ({ ...current, conversationId: id }));
        focusNext.current = restoring ? null : "field";
        return;
      }
      if (result.status === 404) {
        // Ya no existe (o nunca fue de esta cuenta): se empieza una nueva. Al recuperar lo guardado, sin aviso (D-02).
        startNew();
        if (!restoring) setNotice(NOT_FOUND);
        return;
      }
      setNotice(result.message);
    },
    [startNew],
  );

  const openConversation = useCallback(
    (id: string) => {
      setLoading(true);
      setView("thread");
      setNotice(null);
      void read<ConversationDetail>(`/asistente/conversaciones/${id}`).then((result) => applyConversation(id, result, false));
    },
    [applyConversation],
  );

  // Al montar: se quita `?asistente=abierto` de la dirección y se vuelve a cargar la conversación que había abierta (D-02, D-07).
  useEffect(() => {
    if (initial.cleaned !== null) window.history.replaceState(window.history.state, "", initial.cleaned);
    const restoring = initial.state.conversationId;
    if (restoring !== null) void read<ConversationDetail>(`/asistente/conversaciones/${restoring}`).then((result) => applyConversation(restoring, result, true));
  }, [initial, applyConversation]);

  useEffect(() => {
    try {
      window.sessionStorage.setItem(DOCK_KEY, serializeDockState(state));
    } catch {
      // Sin almacenamiento: no se recuerda, pero la ventana funciona.
    }
  }, [state]);

  const openDock = useCallback(() => setState((current) => ({ ...current, open: true })), []);

  const minimize = useCallback(() => {
    setState((current) => ({ ...current, open: false }));
    setView("thread");
  }, []);

  // Al abrirse, el foco irá al campo; al minimizarse, al botón (D-05). Se decide al cambiar, sea cual sea la causa.
  useEffect(() => {
    if (state.open !== wasOpen.current) focusNext.current = state.open ? "field" : "launcher";
    wasOpen.current = state.open;
  }, [state.open]);

  // Escape minimiza mientras la ventana está abierta, también si el foco no está dentro: Safari no enfoca un botón al pulsarlo, y tras «Enviar» el
  // foco puede quedar en el documento. Si otro elemento ya usó la tecla (p. ej. un diálogo de confirmación), no se toca.
  useEffect(() => {
    if (!state.open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !event.defaultPrevented) {
        event.preventDefault();
        minimize();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [state.open, minimize]);

  // La lista se carga la primera vez que se abre la ventana.
  useEffect(() => {
    if (state.open && conversations === null) void read<{ items: ConversationSummary[] }>("/asistente/conversaciones").then(applyList);
  }, [state.open, conversations, applyList]);

  // El foco: al campo al abrir (si está activo) y al botón al minimizar.
  useEffect(() => {
    if (focusNext.current === "launcher" && !state.open) {
      focusNext.current = null;
      launcher.current?.focus();
    } else if (focusNext.current === "field" && state.open && view === "thread" && !loading) {
      const field = panel.current?.querySelector<HTMLTextAreaElement>("textarea");
      if (field && !field.disabled) {
        focusNext.current = null;
        field.focus();
      }
    }
  }, [state.open, view, loading, generation]);

  const onConversation = useCallback((id: string) => setState((current) => ({ ...current, conversationId: id })), []);
  const onSettled = useCallback(() => void loadList(), [loadList]);

  const open = state.open;
  const current = conversations?.find((conversation) => conversation.id === state.conversationId) ?? null;

  return (
    <>
      {open ? null : (
        <Button
          ref={launcher}
          type="button"
          aria-expanded={false}
          aria-controls={panelId}
          onClick={openDock}
          className="fixed right-4 bottom-4 z-40 h-12 rounded-full px-5 shadow-lg"
        >
          <MessageCircle aria-hidden="true" />
          {busy ? "Asistente · escribiendo…" : "Asistente"}
        </Button>
      )}
      <section
        ref={panel}
        id={panelId}
        role="dialog"
        aria-modal="false"
        aria-label="Asistente"
        hidden={!open}
        className={cn(
          "fixed inset-0 z-50 flex-col bg-paper sm:inset-auto sm:right-4 sm:bottom-4 sm:h-[min(640px,calc(100dvh-2rem))] sm:w-[400px] sm:overflow-hidden sm:rounded-panel sm:border sm:border-rule sm:shadow-xl",
          open ? "flex" : "hidden",
        )}
      >
        <header className="grid gap-2 border-b border-rule bg-sheet px-4 py-3">
          <div className="flex items-center justify-between gap-2">
            <h2 className="m-0 text-lg">Asistente</h2>
            <Button type="button" variant="outline" size="sm" onClick={minimize}>
              <Minus aria-hidden="true" />
              Minimizar
            </Button>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button type="button" size="sm" onClick={startNew}>
              <Plus aria-hidden="true" />
              Nueva conversación
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              aria-expanded={view === "list"}
              onClick={() => {
                setView((now) => (now === "list" ? "thread" : "list"));
                void loadList();
              }}
            >
              {conversations === null ? "Conversaciones" : `Conversaciones (${conversations.length})`}
            </Button>
          </div>
        </header>
        <div className="grid min-h-0 flex-1 content-start gap-4 overflow-y-auto px-4 py-4">
          {notice ? (
            <p role="status" className="rounded-md border border-status-doubt-line bg-status-doubt-bg px-3 py-2 text-status-doubt">
              {notice}
            </p>
          ) : null}
          {view === "list" ? (
            <div className="grid gap-2">
              {listError ? (
                <p role="alert" className="text-sm font-semibold text-status-error">
                  {listError}
                </p>
              ) : null}
              {conversations === null ? (
                <p className="text-sm text-ink-soft">Cargando tus conversaciones…</p>
              ) : (
                <ConversationMenu conversations={conversations} currentId={state.conversationId} onOpen={(id) => void openConversation(id)} />
              )}
            </div>
          ) : null}
          {loading ? (
            <p role="status" className="text-sm text-ink-soft">
              Cargando la conversación…
            </p>
          ) : null}
          <div hidden={view !== "thread" || loading} className={cn("min-w-0 gap-3", view === "thread" && !loading ? "grid" : "hidden")}>
            {state.conversationId !== null ? (
              <div className="flex flex-wrap items-start justify-between gap-2">
                <h3 className="m-0 min-w-0 text-base [overflow-wrap:anywhere]">{current?.title ?? "Conversación"}</h3>
                {busy ? null : (
                  <DeleteConversation
                    key={state.conversationId}
                    conversationId={state.conversationId}
                    onDeleted={() => {
                      startNew();
                      void loadList();
                    }}
                  />
                )}
              </div>
            ) : null}
            <Assistant
              key={generation}
              conversationId={loaded?.id ?? null}
              initialMessages={loaded?.messages ?? []}
              onConversation={onConversation}
              onSettled={onSettled}
              onBusyChange={setBusy}
            />
          </div>
        </div>
      </section>
    </>
  );
}
