// Estado de la ventana flotante (SPEC-W-021 §5.2, D-02 y D-07).
import assert from "node:assert/strict";
import { test } from "node:test";

import { CLOSED, consumeOpenParam, parseDockState, serializeDockState } from "./assistant-dock-state.ts";

const ID = "0b0d0a2e-7a66-4c6f-9b0e-1d3a5c7e9f11";

test("sin nada guardado empieza minimizada y sin conversación", () => {
  assert.deepEqual(parseDockState(null), CLOSED);
  assert.deepEqual(CLOSED, { open: false, conversationId: null });
});

test("lo guardado se recupera tal cual", () => {
  for (const state of [
    { open: true, conversationId: ID },
    { open: false, conversationId: ID },
    { open: true, conversationId: null },
  ]) {
    assert.deepEqual(parseDockState(serializeDockState(state)), state);
  }
});

test("lo que no es válido se ignora: minimizada y sin conversación", () => {
  for (const raw of [
    "{roto",
    "null",
    "[]",
    "\"abierta\"",
    JSON.stringify({ open: "true", conversationId: null }),
    JSON.stringify({ conversationId: ID }),
    JSON.stringify({ open: true, conversationId: "../../api/admin" }),
    JSON.stringify({ open: true, conversationId: 7 }),
  ]) {
    assert.deepEqual(parseDockState(raw), CLOSED, raw);
  }
});

test("?asistente=abierto abre la ventana y se quita de la dirección sin tocar lo demás", () => {
  assert.deepEqual(consumeOpenParam("http://localhost:3000/inicio?asistente=abierto"), { open: true, cleaned: "/inicio" });
  assert.deepEqual(consumeOpenParam("http://localhost:3000/gastos?mes=2026-11&asistente=abierto#lista"), {
    open: true,
    cleaned: "/gastos?mes=2026-11#lista",
  });
  assert.deepEqual(consumeOpenParam("http://localhost:3000/inicio"), { open: false, cleaned: null });
  assert.deepEqual(consumeOpenParam("http://localhost:3000/inicio?asistente=1"), { open: false, cleaned: null });
});
