"use client";

import { useActionState, useEffect, useId, useRef, useState, type KeyboardEvent } from "react";

import { Feedback } from "@/components/gestor/feedback";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { otherRoles, roleChangeNote, statusToggle, type Account } from "@/lib/admin";
import { setAccountRole, setAccountStatus } from "@/lib/admin-actions";
import { initialFormState, type FormState } from "@/lib/form-state";
import { isRole, roleLabel } from "@/lib/roles";

type Mode = "role" | "status";

/**
 * «Cambiar rol» y «Suspender» o «Reactivar» de una cuenta, cada uno con una confirmación en la misma fila (sin diálogos del navegador).
 *
 * - **Cambiar rol:** hay que elegir antes el rol nuevo (sin valor por defecto: dar el rol de administrador sin haberlo mirado sería fácil),
 *   así que el foco empieza en el selector y «Confirmar» está desactivado hasta elegir (SPEC-W-015 D-16).
 * - **Suspender y Reactivar:** el foco empieza en «Confirmar».
 * - «Escape» o «Cancelar» cierran la confirmación y el foco vuelve al botón que la abrió.
 *
 * El servidor decide si se puede (403, 404, 409); la interfaz solo ofrece las acciones a las cuentas que no son la propia. Las tablas y las tarjetas
 * están las dos en la página y una va oculta (`display:none`, sin foco ni accesibilidad): este componente sale una vez en cada una, con sus propios ids.
 */
export function AccountActions({ account }: { account: Pick<Account, "id" | "email" | "role" | "status"> }) {
  const uid = useId();
  const [mode, setMode] = useState<Mode | null>(null);
  const [chosen, setChosen] = useState("");
  const roleButton = useRef<HTMLButtonElement>(null);
  const statusButton = useRef<HTMLButtonElement>(null);
  const select = useRef<HTMLSelectElement>(null);
  const confirmStatus = useRef<HTMLButtonElement>(null);
  // Los botones de origen no están montados mientras se confirma: el foco se les devuelve cuando vuelven a pintarse, no al pedir cancelar.
  const refocus = useRef<Mode | null>(null);

  const toggle = statusToggle(account.status, account.email);
  const target = isRole(chosen) ? chosen : null;

  const close = (back: Mode) => {
    refocus.current = back;
    setMode(null);
    setChosen("");
  };

  // Lo último que dijo el servidor, de cualquiera de las dos acciones (se anuncia con `aria-live`).
  const [feedback, setFeedback] = useState<FormState>(initialFormState);
  const [, roleAction, rolePending] = useActionState(async (): Promise<FormState> => {
    const next = await setAccountRole(account.id, chosen);
    setFeedback(next);
    if (next.status === "sent") close("role");
    return next;
  }, initialFormState);
  const [, statusAction, statusPending] = useActionState(async (): Promise<FormState> => {
    const next = await setAccountStatus(account.id, toggle.target);
    setFeedback(next);
    if (next.status === "sent") close("status");
    return next;
  }, initialFormState);

  useEffect(() => {
    if (mode === "role") select.current?.focus();
    else if (mode === "status") confirmStatus.current?.focus();
    else if (refocus.current !== null) {
      (refocus.current === "role" ? roleButton : statusButton).current?.focus();
      refocus.current = null;
    }
  }, [mode]);

  // Mientras la petición está en curso «Cancelar» está desactivado, y Escape tampoco cierra: la confirmación no puede desaparecer a mitad de un cambio.
  const onEscape = (back: Mode) => (event: KeyboardEvent) => {
    if (event.key === "Escape" && !rolePending && !statusPending) close(back);
  };

  return (
    <div className="grid gap-2">
      {mode === "role" ? (
        <form
          action={roleAction}
          role="group"
          aria-label={`Cambiar el rol de ${account.email}`}
          onKeyDown={onEscape("role")}
          className="grid gap-2 rounded-md border border-rule-strong bg-paper p-3"
        >
          <div className="grid gap-1.5">
            <Label htmlFor={`${uid}-rol`} className="text-[13px] font-semibold text-ink-soft">
              Nuevo rol
            </Label>
            <NativeSelect
              id={`${uid}-rol`}
              ref={select}
              value={chosen}
              onChange={(event) => setChosen(event.target.value)}
              aria-describedby={`${uid}-nota`}
              disabled={rolePending}
              className="w-full"
            >
              <option value="" disabled>
                Elige el rol
              </option>
              {otherRoles(account.role).map((role) => (
                <option key={role} value={role}>
                  {roleLabel(role)}
                </option>
              ))}
            </NativeSelect>
          </div>
          <p id={`${uid}-nota`} aria-live="polite" className="text-[13px] text-ink-soft [overflow-wrap:anywhere]">
            {target !== null ? roleChangeNote(account.role, target) : `Ahora es ${roleLabel(account.role).toLowerCase()}. Elige el rol al que pasa.`}
          </p>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" variant={target === "admin" ? "destructive" : "default"} size="sm" disabled={target === null || rolePending}>
              {rolePending ? "Cambiando…" : "Confirmar cambio"}
            </Button>
            <Button type="button" variant="outline" size="sm" onClick={() => close("role")} disabled={rolePending}>
              Cancelar
            </Button>
          </div>
        </form>
      ) : mode === "status" ? (
        <form
          action={statusAction}
          role="group"
          aria-label={`${toggle.button} la cuenta de ${account.email}`}
          onKeyDown={onEscape("status")}
          className={`grid gap-2 rounded-md border p-3 ${toggle.target === "suspended" ? "border-status-error bg-status-error-bg" : "border-rule-strong bg-paper"}`}
        >
          <p className={`text-[14px] font-semibold [overflow-wrap:anywhere] ${toggle.target === "suspended" ? "text-status-error" : ""}`}>{toggle.prompt}</p>
          <div className="flex flex-wrap gap-2">
            <Button
              ref={confirmStatus}
              type="submit"
              variant={toggle.target === "suspended" ? "destructive" : "default"}
              size="sm"
              disabled={statusPending}
            >
              {statusPending ? "Guardando…" : toggle.confirm}
            </Button>
            <Button type="button" variant="outline" size="sm" onClick={() => close("status")} disabled={statusPending}>
              Cancelar
            </Button>
          </div>
        </form>
      ) : (
        <div className="flex flex-wrap gap-2">
          <Button ref={roleButton} type="button" variant="outline" size="sm" aria-label={`Cambiar el rol de ${account.email}`} onClick={() => setMode("role")}>
            Cambiar rol
          </Button>
          <Button
            ref={statusButton}
            type="button"
            variant="outline"
            size="sm"
            aria-label={`${toggle.button} la cuenta de ${account.email}`}
            onClick={() => setMode("status")}
          >
            {toggle.button}
          </Button>
        </div>
      )}
      <Feedback state={feedback} />
    </div>
  );
}
