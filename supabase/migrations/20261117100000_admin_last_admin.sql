-- SPEC-W-015 D-03 · La plataforma no se queda sin administradores, aunque dos se degraden a la vez (ADR-0005).
--
-- Hasta ahora `app.admin_set_role` y `app.admin_set_status` solo prohibían modificarse a uno mismo. Eso basta para un cambio suelto (quien llama es siempre
-- un administrador activo distinto del objetivo, así que queda al menos él), pero no para una carrera: A degrada a B mientras B degrada a A. Cada uno
-- comprueba su propio rol ANTES de que el otro confirme y los dos terminan.
--
-- Cierre: un cerrojo asesor serializa los cambios de cuentas y, tras tomarlo, se vuelve a comprobar que quien llama sigue siendo administrador activo (la
-- sentencia siguiente ve lo que acaba de confirmar el otro). El que pierde la carrera ya no es administrador y recibe `42501`, igual que cualquier
-- cuenta sin permiso. `private.ensure_admin_remains` es la red de seguridad: con las reglas actuales no se alcanza (no hay autogestión), pero se rompería
-- en silencio el día que una spec la permita; se prueba directamente.
--
-- Misma firma y mismos permisos que en la migración base (`create or replace` conserva los `grant`).

-- ¿Queda al menos un administrador activo? Si no, aborta la transacción entera. No es ejecutable por nadie: la llaman las funciones `app.*` (mismo dueño).
create function private.ensure_admin_remains() returns void
language plpgsql stable security definer set search_path = ''
as $$
begin
  if not exists (select 1 from public.profiles p where p.role = 'admin' and p.status = 'active') then
    raise exception 'last_admin' using errcode = 'P0001';
  end if;
end
$$;

create or replace function app.admin_set_role(p_target uuid, p_role public.user_role) returns void
language plpgsql security definer set search_path = ''
as $$
declare
  v_uid uuid := auth.uid();
  v_old public.user_role;
begin
  if not private.is_admin() then
    raise exception 'insufficient_privilege' using errcode = '42501';
  end if;

  -- Un solo cambio de cuenta a la vez. Va ANTES de leer nada del objetivo y se libera al terminar la transacción.
  perform pg_advisory_xact_lock(hashtextextended('admin:accounts', 0));

  -- Otra vez, ya con el cerrojo: quien esperaba puede haber sido degradado por quien lo tenía.
  if not private.is_admin() then
    raise exception 'insufficient_privilege' using errcode = '42501';
  end if;
  if p_target = v_uid then
    raise exception 'cannot_modify_self' using errcode = 'P0001';
  end if;

  select p.role into v_old from public.profiles p where p.id = p_target for update;
  if not found then
    raise exception 'target_not_found' using errcode = 'P0001';
  end if;

  update public.profiles set role = p_role where id = p_target;
  perform private.ensure_admin_remains();

  perform private.log_activity('account', v_uid, 'admin', p_target, 'account.role_changed', 'profile', p_target::text,
                               jsonb_build_object('from', v_old, 'to', p_role));
end
$$;

create or replace function app.admin_set_status(p_target uuid, p_status public.account_status) returns void
language plpgsql security definer set search_path = ''
as $$
declare
  v_uid uuid := auth.uid();
  v_old public.account_status;
begin
  if not private.is_admin() then
    raise exception 'insufficient_privilege' using errcode = '42501';
  end if;

  perform pg_advisory_xact_lock(hashtextextended('admin:accounts', 0));

  if not private.is_admin() then
    raise exception 'insufficient_privilege' using errcode = '42501';
  end if;
  if p_target = v_uid then
    raise exception 'cannot_modify_self' using errcode = 'P0001';
  end if;

  select p.status into v_old from public.profiles p where p.id = p_target for update;
  if not found then
    raise exception 'target_not_found' using errcode = 'P0001';
  end if;

  update public.profiles set status = p_status where id = p_target;
  perform private.ensure_admin_remains();

  perform private.log_activity('account', v_uid, 'admin', p_target, 'account.status_changed', 'profile', p_target::text,
                               jsonb_build_object('from', v_old, 'to', p_status));
end
$$;

revoke all on all functions in schema private from public;
revoke all on all functions in schema app from public;
