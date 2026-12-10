-- SPEC-W-015 §5.2 · Base de conocimiento (KB) del chatbot (RF-019, NFR-06).
--
-- `kb_documents`: un documento es un `document_key` con versiones numeradas (D-04). Estados `draft -> published -> retired`. Un borrador se edita y se descarta;
-- un publicado NO se edita (solo pasa a `retired`); para cambiarlo se crea una versión nueva. Como mucho un borrador y un publicado por `document_key`.
-- `kb_sync`: una sola fila con la revisión de la KB y la última revisión que aceptó el agente (D-07).
--
-- No es dato de nadie: no hay dueño. `created_by` (y `updated_by`) dicen qué administrador lo hizo; son también la columna que usa la matriz de RLS.
-- Solo el administrador LEE (política de abajo). Nadie escribe directamente, ni el administrador ni `service_role` (que además no tiene DELETE en ninguna
-- tabla): toda escritura pasa por las funciones `app.kb_*` de la migración siguiente. Usuario y gestor no tienen ninguna política (NFR-06).
--
-- El texto lo escribe el administrador y es público (ayuda de la app o fuentes oficiales): no lleva datos personales. Se guarda y se muestra como texto plano.

create table public.kb_documents (
  id           uuid primary key default gen_random_uuid(),
  document_key uuid not null,
  version      integer not null,
  kind         text not null,
  title        text not null,
  publisher    text,
  url          text,
  valid_as_of  date,
  body         text not null,
  status       text not null default 'draft',
  -- Si se borra la cuenta del administrador, el documento queda (el trigger deja pasar solo ese cambio a NULL).
  created_by   uuid references public.profiles (id) on delete set null,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  published_at timestamptz,
  retired_at   timestamptz,
  constraint kb_documents_document_key_version_key unique (document_key, version),
  constraint kb_documents_version_positive check (version >= 1),
  -- Los valores de `kind` y de `status` los fijan `kb_documents_kind_rules` y `kb_documents_status_dates`: un valor fuera de lista no cumple ninguna rama.
  -- Título recortado y de una línea; texto sin caracteres de control salvo salto de línea, retorno de carro y tabulación.
  constraint kb_documents_title_shape check (char_length(title) between 1 and 200 and title = btrim(title) and title !~ '[\x01-\x1F\x7F]'),
  constraint kb_documents_body_shape check (char_length(body) between 1 and 50000 and body !~ '[\x01-\x08\x0B\x0C\x0E-\x1F\x7F]'),
  -- `official`: organismo, URL https sin credenciales y vigencia. `app_help`: sin organismo ni URL (la vigencia es opcional).
  constraint kb_documents_kind_rules check (
    (kind = 'official'
      and publisher is not null and char_length(publisher) between 1 and 120 and publisher = btrim(publisher)
      and url is not null and char_length(url) <= 500 and url ~ '^https://[^/@[:space:]]+(/[^[:space:]]*)?$'
      and valid_as_of is not null)
    or (kind = 'app_help' and publisher is null and url is null)
  ),
  constraint kb_documents_status_dates check (
    (status = 'draft' and published_at is null and retired_at is null)
    or (status = 'published' and published_at is not null and retired_at is null)
    or (status = 'retired' and published_at is not null and retired_at is not null)
  )
);

-- Una sola versión publicada y un solo borrador por documento: lo garantiza la base, también ante dos peticiones a la vez.
create unique index kb_one_published_per_key on public.kb_documents (document_key) where status = 'published';
create unique index kb_one_draft_per_key on public.kb_documents (document_key) where status = 'draft';
create index kb_documents_by_status on public.kb_documents (status, updated_at desc, id);

create table public.kb_sync (
  id              boolean primary key default true,
  revision        bigint not null default 0,
  synced_revision bigint not null default 0,
  synced_at       timestamptz,
  last_error_code text,
  updated_by      uuid references public.profiles (id) on delete set null,
  constraint kb_sync_single_row check (id),
  constraint kb_sync_revision_values check (revision >= 0 and synced_revision between 0 and revision),
  constraint kb_sync_last_error_code check (last_error_code is null
    or last_error_code in ('agents_unavailable', 'agents_rejected', 'agents_invalid_response'))
);

insert into public.kb_sync default values;

alter table public.kb_documents enable row level security;
alter table public.kb_documents force row level security;
alter table public.kb_sync enable row level security;
alter table public.kb_sync force row level security;
revoke all on public.kb_documents, public.kb_sync from public, anon, authenticated, service_role;

-- Administrador: lee. Usuario y gestor: nada (NFR-06). Nadie escribe por aquí.
create policy kb_documents_select_admin on public.kb_documents for select to authenticated
  using (private.is_admin());
create policy kb_sync_select_admin on public.kb_sync for select to authenticated
  using (private.is_admin());

grant select on public.kb_documents, public.kb_sync to authenticated;

-- Inmutabilidad de lo publicado, venga la sentencia de donde venga (modelo: facturas, W-007). El dueño de la base puede hacer
-- `ALTER TABLE … DISABLE TRIGGER`; ningún trigger puede impedirlo.
--   · `id`, `document_key`, `version` y `created_at` no cambian nunca; `created_by` solo pasa a NULL (la acción `on delete set null` de la clave ajena).
--   · Un borrador cambia como sea, pero no salta a `retired`.
--   · Un publicado solo pasa a `retired` (con `retired_at`); su contenido no cambia.
--   · Un retirado no cambia.
--   · Solo se borran borradores. TRUNCATE, nunca.
create function private.kb_documents_guard() returns trigger
language plpgsql set search_path = ''
as $$
declare
  v_loose text[] := array['created_by', 'updated_at'];
  v_moving text[] := array['created_by', 'updated_at', 'status', 'retired_at'];
begin
  if tg_op = 'DELETE' then
    if old.status <> 'draft' then
      raise exception 'kb_document_immutable' using errcode = 'P0001';
    end if;
    return old;
  end if;

  if new.id <> old.id or new.document_key <> old.document_key or new.version <> old.version or new.created_at <> old.created_at
     or (new.created_by is distinct from old.created_by and new.created_by is not null) then
    raise exception 'kb_document_immutable' using errcode = 'P0001';
  end if;

  if old.status = 'draft' then
    if new.status = 'retired' then
      raise exception 'kb_document_immutable' using errcode = 'P0001';
    end if;
    return new;
  end if;

  -- Publicado o retirado: solo cambian `created_by` (a NULL) y `updated_at`...
  if (to_jsonb(new) - v_loose) = (to_jsonb(old) - v_loose) then
    return new;
  end if;
  -- ... o un publicado se retira, sin tocar nada más.
  if old.status = 'published' and new.status = 'retired' and (to_jsonb(new) - v_moving) = (to_jsonb(old) - v_moving) then
    return new;
  end if;
  raise exception 'kb_document_immutable' using errcode = 'P0001';
end
$$;

create function private.kb_no_truncate() returns trigger
language plpgsql set search_path = ''
as $$
begin
  raise exception 'kb_document_immutable' using errcode = 'P0001';
end
$$;

create trigger kb_documents_guard before update or delete on public.kb_documents
  for each row execute function private.kb_documents_guard();
create trigger kb_documents_no_truncate before truncate on public.kb_documents
  for each statement execute function private.kb_no_truncate();
create trigger kb_sync_no_truncate before truncate on public.kb_sync
  for each statement execute function private.kb_no_truncate();
-- La fila única de `kb_sync` no se borra: las funciones suponen que existe.
create trigger kb_sync_no_delete before delete on public.kb_sync
  for each row execute function private.kb_no_truncate();

revoke all on all functions in schema private from public;
