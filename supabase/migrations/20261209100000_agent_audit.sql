-- SPEC-W-011 hito 2 · Auditoría de las lecturas del agente (D-10).
--
-- El servidor MCP lee los datos de la persona en una transacción de solo lectura y, en otra corta, anota aquí que lo hizo. La función exige el rol
-- `usuario` activo (`private.app_role()` ya exige `status = 'active'`, así que un gestor, un administrador o una cuenta suspendida reciben `42501`) y
-- nunca guarda lo leído: la herramienta es de una lista cerrada y los parámetros, de claves cerradas con valores simples. El texto de `cliente`
-- no entra nunca; solo `tiene_cliente`. Categoría `data`: no sale en «Qué ha consultado tu gestor», que lista la categoría `access`.

create function app.log_agent_read(
  p_tool text,
  p_params jsonb,
  p_conversation uuid,
  p_duration_ms integer,
  p_ok boolean
) returns void
language plpgsql security definer set search_path = ''
as $$
declare
  v_uid uuid := auth.uid();
  v_params jsonb := coalesce(p_params, '{}'::jsonb);
begin
  if private.app_role() is distinct from 'usuario'::public.user_role then
    raise exception 'insufficient_privilege' using errcode = '42501';
  end if;
  if p_tool is null or p_tool not in ('buscar_facturas', 'resumen_mes', 'resumen_anio', 'borrador_trimestre', 'gastos_por_categoria') then
    raise exception 'invalid_read' using errcode = 'P0001', detail = 'tool';
  end if;
  if jsonb_typeof(v_params) <> 'object' or exists (
       select 1
         from jsonb_each(v_params) e
        where e.key not in ('tipo', 'desde', 'hasta', 'tiene_cliente', 'ambito', 'estado_cobro', 'limite', 'anio', 'mes', 'trimestre', 'modelo')
           or jsonb_typeof(e.value) not in ('string', 'number', 'boolean')
           or (jsonb_typeof(e.value) = 'string' and char_length(e.value #>> '{}') > 32)) then
    raise exception 'invalid_read' using errcode = 'P0001', detail = 'params';
  end if;
  if p_duration_ms is null or p_duration_ms < 0 or p_duration_ms > 600000 then
    raise exception 'invalid_read' using errcode = 'P0001', detail = 'duration';
  end if;
  if p_ok is null then
    raise exception 'invalid_read' using errcode = 'P0001', detail = 'ok';
  end if;

  perform private.log_activity(
    'data', v_uid, 'usuario', v_uid, 'agent.tool_called', 'mcp_tool', p_tool,
    jsonb_build_object('params', v_params, 'conv', p_conversation, 'duration_ms', p_duration_ms, 'ok', p_ok));
end
$$;

-- Las funciones nuevas nacen con EXECUTE para PUBLIC: se retira. Solo `authenticated` llega a la función.
revoke all on all functions in schema private from public;
revoke all on all functions in schema app from public;
grant execute on function app.log_agent_read(text, jsonb, uuid, integer, boolean) to authenticated;
