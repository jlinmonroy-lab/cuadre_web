// La administración por la API (SPEC-W-015 hito 7): preparar documentos de la base de conocimiento y dejarla limpia al terminar, sin pasar por la interfaz cuando la
// prueba no trata de eso. NUNCA se usa para lo que la prueba comprueba: lo que se mira se hace por la pantalla.
//
// Igual que `GestorApi`, inicia sesión en GoTrue como Adán (la contraseña del seed) y habla con la API con ese token; no usa nunca la service key y ni el token ni la clave
// pública se escriben en ningún sitio. Los datos son sintéticos. Un documento retirado NO se puede borrar (es inmutable): lo que se retira queda, por eso cada prueba usa
// títulos con una etiqueta única y ninguna cuenta cifras absolutas.
import type { APIRequestContext } from "@playwright/test";

import { PEOPLE, SEED_PASSWORD } from "./env";
import { supabaseConfig } from "./ledger";

export type KbSummary = { id: string; document_key: string; version: number; kind: "app_help" | "official"; title: string; status: "draft" | "published" | "retired" };
export type KbInput = { kind: "app_help" | "official"; title: string; body: string; publisher?: string; url?: string; valid_as_of?: string };
export type KbSyncState = { revision: number; synced_revision: number; status: "synced" | "pending"; last_error_code: string | null };

export class AdminApi {
  private token: string | undefined;
  private readonly request: APIRequestContext;
  private readonly apiUrl: string;

  constructor(request: APIRequestContext, apiUrl: string) {
    this.request = request;
    this.apiUrl = apiUrl;
  }

  private async bearer(): Promise<string> {
    if (this.token) return this.token;
    const { url, anonKey } = supabaseConfig();
    const response = await this.request.post(`${url}/auth/v1/token?grant_type=password`, {
      headers: { apikey: anonKey },
      data: { email: PEOPLE.adan.email, password: SEED_PASSWORD },
    });
    if (!response.ok()) throw new Error(`No se pudo iniciar sesión como administrador para preparar la base de conocimiento (HTTP ${response.status()}).`);
    const body = (await response.json()) as { access_token?: string };
    if (!body.access_token) throw new Error("GoTrue no devolvió ninguna sesión.");
    this.token = body.access_token;
    return this.token;
  }

  private async call<T>(method: "GET" | "POST", route: string, data?: unknown): Promise<T | null> {
    const response = await this.request.fetch(`${this.apiUrl}${route}`, {
      method,
      headers: { Authorization: `Bearer ${await this.bearer()}` },
      ...(data === undefined ? {} : { data }),
    });
    if (!response.ok()) {
      const problem = (await response.json().catch(() => ({}))) as { code?: string };
      // Ni la ruta con su id ni el cuerpo (el texto del documento) van al mensaje.
      throw new Error(`${method} ${(route.split("?")[0] ?? route).replace(/[0-9a-f-]{36}/g, ":id")} respondió ${response.status()}${problem.code ? ` (${problem.code})` : ""}.`);
    }
    return response.status() === 204 ? null : ((await response.json()) as T);
  }

  /** Crea un borrador (preparación: lo que se prueba del alta es el formulario, no esto). */
  async createDraft(input: KbInput): Promise<KbSummary> {
    return (await this.call<KbSummary>("POST", "/api/admin/knowledge", input))!;
  }

  async documents(status: KbSummary["status"]): Promise<KbSummary[]> {
    return (await this.call<KbSummary[]>("GET", `/api/admin/knowledge?status=${status}`)) ?? [];
  }

  async sync(): Promise<KbSyncState> {
    return (await this.call<KbSyncState>("GET", "/api/admin/knowledge-sync"))!;
  }

  /**
   * Deja la base de conocimiento sin nada de esta prueba: descarta sus borradores y retira lo que publicó (un retirado ya no se toca). Reconoce lo suyo por la etiqueta
   * única de sus títulos; una lista devuelve como mucho 200 documentos, los más recientes, que es donde está lo que la prueba acaba de crear.
   */
  async cleanup(tag: string): Promise<void> {
    for (const draft of await this.documents("draft")) {
      if (draft.title.includes(tag)) await this.call("POST", `/api/admin/knowledge/${draft.id}/discard`);
    }
    for (const published of await this.documents("published")) {
      if (published.title.includes(tag)) await this.call("POST", `/api/admin/knowledge/${published.id}/retire`);
    }
  }
}
