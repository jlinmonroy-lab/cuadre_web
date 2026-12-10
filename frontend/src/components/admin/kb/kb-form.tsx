"use client";

import { useActionState, useEffect, useRef, useState, type KeyboardEvent } from "react";

import { ErrorSummary } from "@/components/error-summary";
import { FormRow } from "@/components/form-row";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/native-select";
import { initialFormState, type FormState } from "@/lib/form-state";
import { KB_KINDS, KB_FORM_FIELDS, NEW_KB_VALUES, asksForSource, valuesFromDocument, type KbDocument } from "@/lib/kb";
import { submitKbDraft } from "@/lib/kb-actions";
import { Feedback } from "@/components/gestor/feedback";

const TEXTAREA =
  "min-h-64 w-full rounded-lg border border-input bg-white px-3 py-2 text-[15px] outline-none focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/60 aria-invalid:border-destructive aria-invalid:ring-3 aria-invalid:ring-destructive/20";

/**
 * El formulario de un borrador (`document` nulo = documento nuevo). El servidor valida TODO y devuelve todos los errores a la vez: cada texto va junto a su
 * campo y en el resumen. Qué campos se piden depende del tipo solo en lo visible (el organismo y la URL son de las fuentes oficiales); lo que no se ve no se envía.
 *
 * «Guardar y publicar» cambia lo que responde el asistente: pide una confirmación en la misma página (sin diálogos del navegador), con el foco en «Sí, guardar y
 * publicar»; «Cancelar» o `Escape` la cierran y devuelven el foco al botón de origen. Mientras la petición está en curso (puede esperar al asistente) ni «Cancelar»
 * ni `Escape` cierran nada. Un documento nuevo solo se crea: se publica desde su página, ya guardado (D-21).
 */
export function KbForm({ document }: { document: KbDocument | null }) {
  const id = document?.id ?? null;
  const initial = document ? valuesFromDocument(document) : NEW_KB_VALUES;
  const [confirming, setConfirming] = useState(false);
  const publishButton = useRef<HTMLButtonElement>(null);
  const confirmButton = useRef<HTMLButtonElement>(null);
  // El botón de origen no está montado mientras se confirma: el foco se le devuelve cuando vuelve a pintarse, no al pedir cancelar.
  const refocus = useRef(false);

  const [state, action, pending] = useActionState(async (previous: FormState, formData: FormData): Promise<FormState> => {
    const next = await submitKbDraft(id, previous, formData);
    setConfirming(false);
    return next;
  }, initialFormState);

  const values = state.values ?? initial;
  // El tipo que se está eligiendo manda sobre lo que se enseña. Cuando la acción devuelve valores nuevos (se guardó, o hubo errores y vuelven los tecleados), se
  // resincroniza (ajuste de estado al cambiar la entrada, como en el formulario de clientes).
  const [picked, setPicked] = useState({ source: state, kind: values["kind"] ?? "app_help" });
  let kind = picked.kind;
  if (picked.source !== state) {
    kind = values["kind"] ?? "app_help";
    setPicked({ source: state, kind });
  }
  const official = asksForSource(kind);

  useEffect(() => {
    if (confirming) confirmButton.current?.focus();
    else if (refocus.current) {
      publishButton.current?.focus();
      refocus.current = false;
    }
  }, [confirming]);

  const cancel = () => {
    refocus.current = true;
    setConfirming(false);
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === "Escape" && confirming && !pending) cancel();
  };

  const prefix = id === null ? "doc-nuevo" : "doc";
  const shown = KB_FORM_FIELDS.filter((name) => official || (name !== "publisher" && name !== "url"));
  const fieldIds = Object.fromEntries(shown.map((name) => [name, `${prefix}-${name}`]));
  const errors = state.fieldErrors ?? {};

  return (
    <form action={action} noValidate onKeyDown={onKeyDown} className="grid max-w-3xl gap-4">
      <ErrorSummary state={state} fieldIds={fieldIds} />
      <div className="grid gap-4 [grid-template-columns:repeat(auto-fill,minmax(240px,1fr))]">
        <FormRow idPrefix={prefix} name="kind" label="Tipo" error={errors["kind"]}>
          {(control) => (
            // `key`: React solo aplica el `defaultValue` de un <select> al montarlo y, al terminar la acción, reinicia el formulario a ese valor inicial.
            <NativeSelect
              key={values["kind"] ?? ""}
              {...control}
              name="kind"
              defaultValue={values["kind"] ?? "app_help"}
              onChange={(event) => setPicked({ source: state, kind: event.target.value })}
            >
              {KB_KINDS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </NativeSelect>
          )}
        </FormRow>
        <FormRow idPrefix={prefix} name="valid_as_of" label="Vigencia" error={errors["valid_as_of"]} hint={official ? "Fecha de la fuente. Obligatoria." : "Fecha de la información. Opcional."}>
          {(control) => <Input {...control} name="valid_as_of" type="date" defaultValue={values["valid_as_of"] ?? ""} />}
        </FormRow>
      </div>
      <FormRow idPrefix={prefix} name="title" label="Título" error={errors["title"]} hint="Hasta 200 caracteres, en una sola línea.">
        {(control) => <Input {...control} name="title" autoComplete="off" defaultValue={values["title"] ?? ""} />}
      </FormRow>
      {official ? (
        <div className="grid gap-4 [grid-template-columns:repeat(auto-fill,minmax(240px,1fr))]">
          <FormRow idPrefix={prefix} name="publisher" label="Organismo" error={errors["publisher"]} hint="Quién publica la fuente, por ejemplo AEAT.">
            {(control) => <Input {...control} name="publisher" autoComplete="off" defaultValue={values["publisher"] ?? ""} />}
          </FormRow>
          <FormRow idPrefix={prefix} name="url" label="Enlace a la fuente" error={errors["url"]} hint="Una dirección que empiece por https.">
            {(control) => <Input {...control} name="url" inputMode="url" autoComplete="off" autoCapitalize="none" spellCheck={false} defaultValue={values["url"] ?? ""} />}
          </FormRow>
        </div>
      ) : null}
      <FormRow
        idPrefix={prefix}
        name="body"
        label="Texto"
        error={errors["body"]}
        hint="Texto plano, hasta 50.000 caracteres: no se interpreta HTML ni Markdown. No pegues datos personales ni de clientes."
      >
        {(control) => <textarea {...control} name="body" rows={14} defaultValue={values["body"] ?? ""} className={TEXTAREA} />}
      </FormRow>

      {confirming ? (
        <div role="group" aria-label="Confirmar la publicación" className="grid gap-2 rounded-md border border-status-error bg-status-error-bg p-3">
          <p className="text-[14px] font-semibold text-status-error">
            ¿Guardar y publicar este documento? El asistente empezará a consultarlo y, si es una versión nueva, la anterior se retira.
          </p>
          <div className="flex flex-wrap gap-2">
            <Button ref={confirmButton} type="submit" name="intent" value="publish" variant="destructive" disabled={pending}>
              {pending ? "Publicando…" : "Sí, guardar y publicar"}
            </Button>
            <Button type="button" variant="outline" onClick={cancel} disabled={pending}>
              Cancelar
            </Button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-3">
          <Button type="submit" name="intent" value="save" disabled={pending}>
            {pending ? "Guardando…" : id === null ? "Crear borrador" : "Guardar borrador"}
          </Button>
          {id === null ? null : (
            <Button ref={publishButton} type="button" variant="outline" onClick={() => setConfirming(true)}>
              Guardar y publicar
            </Button>
          )}
          <Feedback state={state.status === "error" ? { status: "idle" } : state} />
        </div>
      )}
    </form>
  );
}
