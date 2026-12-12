---
tipo: spec
id: SPEC-W-022
titulo: El registro agents_chat marca ok las respuestas que llegaron completas
estado: hecha
prioridad: should
riesgo: bajo
historias: [US-002]
requisitos: [RF-016]
adr: [0012]
depende_de: [SPEC-W-004]
bloquea: []
fecha: 2026-12-12
---

# SPEC-W-022 · El registro `agents_chat` marca `ok` las respuestas completas

## 1. Contexto

- `HttpAgentsClient.stream_chat` escribe un registro `agents_chat` al cerrarse, con `outcome`, `terminal` y las cifras del flujo (SPEC-W-004).
- Al probar el servicio real (2026-12-11) una respuesta completa salió como `outcome: cancelled`, sin `terminal` ni `agent_trace_id`, aunque
  `chat_stream` la registró como `complete`.
- **Causa:** el cliente anota el frame terminal **después** de entregarlo (`yield`). `cuadre.chat.service` deja de leer al recibir `done` o `error` y
  cierra el generador, así que la anotación nunca se ejecuta.
- **Efecto:** las respuestas completas se cuentan como cortadas por el navegador y se pierde el `agent_trace_id`, que sirve para cruzar la traza con
  cuadre-agents.

## 2. Objetivo

Que `agents_chat` diga lo que pasó con el flujo del agente, aunque quien lo consume cierre el generador justo después del frame terminal.

## 3. Alcance

- `backend/src/cuadre/agents/http.py`: anotar `terminal` y `agent_trace_id` antes de entregar el frame terminal, y dar `outcome: ok` cuando ese
  frame llegó.
- Pruebas en `backend/tests/agents/test_http_chat.py`.

## 4. Exclusiones

- Cambios en C2, en `FakeAgentsClient`, en `cuadre.chat`, en la base de datos o en el frontend.
- El registro `chat_stream`, que ya es correcto.
- Un `outcome` distinto para el frame `error` del agente: sigue como hasta ahora (`ok`, con `terminal: error`), porque el cliente entregó el flujo entero.

## 5. Contrato de interfaces

Sin cambios de firma ni de campos. Valores de `outcome` en `agents_chat`:

| Situación | `outcome` | `terminal` | Nivel |
|---|---|---|---|
| Llegó `done` o `error`, se cierre como se cierre después | `ok` | `done` o `error` | INFO |
| El generador se cierra o se cancela antes del frame terminal | `cancelled` | `null` | INFO |
| `AgentsError` | su código | `null` | WARNING |

## 6. Restricciones

- El registro sigue sin llevar texto de la persona ni del agente, ni el token (NFR-11, SPEC-W-004 D-13).
- `agent_trace_id` se recorta a 200 caracteres, como hasta ahora.

## 7. Criterios de aceptación

- **AC-01** *Given* un flujo que termina en `done`; *When* quien lo consume cierra el generador al recibir ese frame; *Then* hay un solo registro
  `agents_chat` con `outcome: ok`, `terminal: done` y el `agent_trace_id` del agente.
- **AC-02** *Given* un flujo que termina en `error`; *When* se cierra el generador al recibir ese frame; *Then* `outcome: ok` y `terminal: error`.
- **AC-03** *Given* un flujo sin terminar; *When* se cierra el generador antes del frame terminal; *Then* `outcome: cancelled` y `terminal` nulo
  (comportamiento actual, ya cubierto).

## 8. Verificación ejecutable

```powershell
.\.venv\Scripts\Activate.ps1
ruff check backend ; ruff format --check backend
pytest backend/tests/agents backend/tests/chat -q
pytest backend/tests/rls -m rls -q
```

## Anexo A · Registro

### A.0 Implementación · 2026-12-12

- Las dos pruebas nuevas (AC-01 y AC-02) fallaban antes del cambio con `cancelled` y `terminal` nulo.
- Después: `ruff` en verde, 860 pruebas de `agents` y `chat` y 2.038 de RLS, en local.
- Pendiente: el CI. No se ha repetido la prueba con el servicio real, que llama a la API de Claude y tiene coste.

### Cierre · 2026-12-12

- CI de GitHub en verde en las seis comprobaciones sobre c986173 (run 49018482611) y PR #7 fusionada en main (368d42a) por la persona el 2026-12-12.
- No se ha repetido la prueba con el servicio real de agentes, que tiene coste.
