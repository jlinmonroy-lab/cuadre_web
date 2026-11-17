-- SPEC-W-015 §5.2 · Escrituras de la base de conocimiento. `SECURITY DEFINER` con `search_path = ''`; errores `P0001` con código estable; `42501` si no es
-- administrador activo. Es el ÚNICO camino de escritura de `kb_documents` y `kb_sync`.
--
-- Códigos: `kb_not_found`, `kb_wrong_state`, `kb_limit_reached` (más de 200 publicados), `invalid_kb_document` (con el campo que falla en el `DETAIL`),
-- `invalid_sync_revision` e `invalid_sync_error`. Los CHECK y los triggers de la migración anterior son la red de seguridad si alguien salta estas funciones.
--
-- Auditoría (D-08): `activity_log`, categoría `account`, sin dueño (es de la plataforma, no de una persona), con `{document_key, version, kind}`.
-- NUNCA el título, el texto, el organismo ni la URL.
--
-- Publicar y retirar toman la fila única de `kb_sync` con `for update`: dos cambios de publicación a la vez se ponen en fila, así que el tope de 200 y la
-- revisión no se cuentan mal. El reloj es el de la base de datos (`now()`).

-- Guarda un borrador. Con `p_id` nulo crea un documento nuevo (clave nueva, versión 1); con uno, actualiza ese borrador.
-- `p_values`: {kind, title, body, publisher, url, valid_as_of}. Los textos vacíos cuentan como ausentes. Valida en un orden fijo y dice solo el primer
-- campo que falla (la API calcula todos a la vez con las reglas puras; esto es la comprobación de la base).
create function app.kb_save_draft(p_id uuid, p_values jsonb) returns uuid
language plpgsql security definer set search_path = ''
as $$
declare
  v_uid uuid := (select auth.uid());
  v_kind text;
  v_title text;
  v_body text;
  v_publisher text;
  v_url text;
  v_date_text text;
  v_valid date;
  v_doc public.kb_documents%rowtype;
  v_id uuid;
begin
  if not private.is_admin() then
    raise exception 'insufficient_privilege' using errcode = '42501';
  end if;
  if p_values is null or jsonb_typeof(p_values) <> 'object' then
    raise exception 'invalid_kb_document' using errcode = 'P0001', detail = 'values';
  end if;

  v_title := btrim(coalesce(p_values ->> 'title', ''));
  v_kind := nullif(btrim(coalesce(p_values ->> 'kind', '')), '');
  v_body := coalesce(p_values ->> 'body', '');
  v_publisher := nullif(btrim(coalesce(p_values ->> 'publisher', '')), '');
  v_url := nullif(btrim(coalesce(p_values ->> 'url', '')), '');
  v_date_text := nullif(btrim(coalesce(p_values ->> 'valid_as_of', '')), '');

  if char_length(v_title) not between 1 and 200 or v_title ~ '[\x01-\x1F\x7F]' then
    raise exception 'invalid_kb_document' using errcode = 'P0001', detail = 'title';
  end if;
  if v_kind is null or v_kind not in ('app_help', 'official') then
    raise exception 'invalid_kb_document' using errcode = 'P0001', detail = 'kind';
  end if;
  if char_length(v_body) not between 1 and 50000 or btrim(v_body) = '' or v_body ~ '[\x01-\x08\x0B\x0C\x0E-\x1F\x7F]' then
    raise exception 'invalid_kb_document' using errcode = 'P0001', detail = 'body';
  end if;

  if v_kind = 'official' then
    if v_publisher is null or char_length(v_publisher) > 120 then
      raise exception 'invalid_kb_document' using errcode = 'P0001', detail = 'publisher';
    end if;
    if v_url is null or char_length(v_url) > 500 or v_url !~ '^https://[^/@[:space:]]+(/[^[:space:]]*)?$' then
      raise exception 'invalid_kb_document' using errcode = 'P0001', detail = 'url';
    end if;
  else
    if v_publisher is not null then
      raise exception 'invalid_kb_document' using errcode = 'P0001', detail = 'publisher';
    end if;
    if v_url is not null then
      raise exception 'invalid_kb_document' using errcode = 'P0001', detail = 'url';
    end if;
  end if;

  if v_date_text is not null then
    if v_date_text !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' then
      raise exception 'invalid_kb_document' using errcode = 'P0001', detail = 'valid_as_of';
    end if;
    begin
      v_valid := v_date_text::date;
    exception when invalid_datetime_format or datetime_field_overflow then
      raise exception 'invalid_kb_document' using errcode = 'P0001', detail = 'valid_as_of';
    end;
  end if;
  -- Una fuente oficial lleva vigencia y no puede ser de un día que aún no ha llegado (hoy, en Madrid).
  if v_kind = 'official' and (v_valid is null or v_valid > (now() at time zone 'Europe/Madrid')::date) then
    raise exception 'invalid_kb_document' using errcode = 'P0001', detail = 'valid_as_of';
  end if;

  if p_id is null then
    insert into public.kb_documents (document_key, version, kind, title, publisher, url, valid_as_of, body, created_by)
    values (gen_random_uuid(), 1, v_kind, v_title, v_publisher, v_url, v_valid, v_body, v_uid)
    returning * into v_doc;
  else
    select d.* into v_doc from public.kb_documents d where d.id = p_id for update;
    if not found then
      raise exception 'kb_not_found' using errcode = 'P0001';
    end if;
    if v_doc.status <> 'draft' then
      raise exception 'kb_wrong_state' using errcode = 'P0001';
    end if;
    update public.kb_documents
       set kind = v_kind, title = v_title, publisher = v_publisher, url = v_url, valid_as_of = v_valid, body = v_body, updated_at = now()
     where id = p_id
     returning * into v_doc;
  end if;
  v_id := v_doc.id;

  perform private.log_activity('account', v_uid, 'admin', null, 'kb.document_saved', 'kb_document', v_id::text,
                               jsonb_build_object('document_key', v_doc.document_key, 'version', v_doc.version, 'kind', v_doc.kind));
  return v_id;
end
$$;

-- Crea un borrador a partir de la última versión publicada o retirada del documento. Con un borrador abierto no hay otro.
create function app.kb_new_version(p_document_key uuid) returns uuid
language plpgsql security definer set search_path = ''
as $$
declare
  v_uid uuid := (select auth.uid());
  v_src public.kb_documents%rowtype;
  v_doc public.kb_documents%rowtype;
begin
  if not private.is_admin() then
    raise exception 'insufficient_privilege' using errcode = '42501';
  end if;

  -- Bloquea la última versión: dos «nueva versión» a la vez se ponen en fila y la segunda ve el borrador de la primera.
  select d.* into v_src from public.kb_documents d
   where d.document_key = p_document_key order by d.version desc limit 1 for update;
  if not found then
    raise exception 'kb_not_found' using errcode = 'P0001';
  end if;
  -- Un borrador abierto es siempre la última versión (una versión nueva sale de `max(version) + 1`), y el índice `kb_one_draft_per_key` lo respalda.
  if v_src.status = 'draft' then
    raise exception 'kb_wrong_state' using errcode = 'P0001';
  end if;

  insert into public.kb_documents (document_key, version, kind, title, publisher, url, valid_as_of, body, created_by)
  values (v_src.document_key, v_src.version + 1, v_src.kind, v_src.title, v_src.publisher, v_src.url, v_src.valid_as_of, v_src.body, v_uid)
  returning * into v_doc;

  perform private.log_activity('account', v_uid, 'admin', null, 'kb.document_saved', 'kb_document', v_doc.id::text,
                               jsonb_build_object('document_key', v_doc.document_key, 'version', v_doc.version, 'kind', v_doc.kind));
  return v_doc.id;
end
$$;

-- Borra un borrador (nunca un publicado ni un retirado).
create function app.kb_discard_draft(p_id uuid) returns void
language plpgsql security definer set search_path = ''
as $$
declare
  v_uid uuid := (select auth.uid());
  v_doc public.kb_documents%rowtype;
begin
  if not private.is_admin() then
    raise exception 'insufficient_privilege' using errcode = '42501';
  end if;

  select d.* into v_doc from public.kb_documents d where d.id = p_id for update;
  if not found then
    raise exception 'kb_not_found' using errcode = 'P0001';
  end if;
  if v_doc.status <> 'draft' then
    raise exception 'kb_wrong_state' using errcode = 'P0001';
  end if;

  delete from public.kb_documents where id = p_id;

  perform private.log_activity('account', v_uid, 'admin', null, 'kb.document_discarded', 'kb_document', p_id::text,
                               jsonb_build_object('document_key', v_doc.document_key, 'version', v_doc.version, 'kind', v_doc.kind));
end
$$;

-- Publica un borrador: retira la versión publicada anterior del mismo documento (en la misma transacción), sube la revisión y devuelve la nueva.
create function app.kb_publish(p_id uuid) returns bigint
language plpgsql security definer set search_path = ''
as $$
declare
  v_uid uuid := (select auth.uid());
  v_doc public.kb_documents%rowtype;
  v_revision bigint;
begin
  if not private.is_admin() then
    raise exception 'insufficient_privilege' using errcode = '42501';
  end if;

  perform 1 from public.kb_sync s where s.id for update;

  select d.* into v_doc from public.kb_documents d where d.id = p_id for update;
  if not found then
    raise exception 'kb_not_found' using errcode = 'P0001';
  end if;
  if v_doc.status <> 'draft' then
    raise exception 'kb_wrong_state' using errcode = 'P0001';
  end if;

  -- El tope cuenta los documentos publicados distintos de este: publicar su versión nueva sustituye a la anterior, no suma.
  if (select count(*) from public.kb_documents d where d.status = 'published' and d.document_key <> v_doc.document_key) >= 200 then
    raise exception 'kb_limit_reached' using errcode = 'P0001';
  end if;

  update public.kb_documents
     set status = 'retired', retired_at = now(), updated_at = now()
   where document_key = v_doc.document_key and status = 'published';
  update public.kb_documents
     set status = 'published', published_at = now(), updated_at = now()
   where id = p_id;
  update public.kb_sync set revision = revision + 1, updated_by = v_uid where id returning revision into v_revision;

  perform private.log_activity('account', v_uid, 'admin', null, 'kb.document_published', 'kb_document', p_id::text,
                               jsonb_build_object('document_key', v_doc.document_key, 'version', v_doc.version, 'kind', v_doc.kind));
  return v_revision;
end
$$;

-- Retira un documento publicado, sube la revisión y devuelve la nueva.
create function app.kb_retire(p_id uuid) returns bigint
language plpgsql security definer set search_path = ''
as $$
declare
  v_uid uuid := (select auth.uid());
  v_doc public.kb_documents%rowtype;
  v_revision bigint;
begin
  if not private.is_admin() then
    raise exception 'insufficient_privilege' using errcode = '42501';
  end if;

  perform 1 from public.kb_sync s where s.id for update;

  select d.* into v_doc from public.kb_documents d where d.id = p_id for update;
  if not found then
    raise exception 'kb_not_found' using errcode = 'P0001';
  end if;
  if v_doc.status <> 'published' then
    raise exception 'kb_wrong_state' using errcode = 'P0001';
  end if;

  update public.kb_documents set status = 'retired', retired_at = now(), updated_at = now() where id = p_id;
  update public.kb_sync set revision = revision + 1, updated_by = v_uid where id returning revision into v_revision;

  perform private.log_activity('account', v_uid, 'admin', null, 'kb.document_retired', 'kb_document', p_id::text,
                               jsonb_build_object('document_key', v_doc.document_key, 'version', v_doc.version, 'kind', v_doc.kind));
  return v_revision;
end
$$;

-- Guarda el resultado de sincronizar la revisión `p_revision` con el agente. `p_error` nulo = el agente la aceptó.
--   · Éxito: `synced_revision` solo avanza; el código de error se borra solo si esa era la revisión vigente (si ya hay otra, sigue pendiente).
--   · Fallo: se guarda el código, salvo que ya haya una revisión posterior sincronizada (resultado atrasado).
-- Una revisión mayor que la vigente no existe: `invalid_sync_revision`.
create function app.kb_mark_synced(p_revision bigint, p_error text) returns void
language plpgsql security definer set search_path = ''
as $$
declare
  v_uid uuid := (select auth.uid());
  v_sync public.kb_sync%rowtype;
begin
  if not private.is_admin() then
    raise exception 'insufficient_privilege' using errcode = '42501';
  end if;

  select s.* into v_sync from public.kb_sync s where s.id for update;
  if p_revision is null or p_revision < 0 or p_revision > v_sync.revision then
    raise exception 'invalid_sync_revision' using errcode = 'P0001';
  end if;
  if p_error is not null and p_error not in ('agents_unavailable', 'agents_rejected', 'agents_invalid_response') then
    raise exception 'invalid_sync_error' using errcode = 'P0001';
  end if;

  if p_error is null then
    update public.kb_sync
       set synced_revision = greatest(synced_revision, p_revision),
           synced_at = now(),
           last_error_code = case when p_revision = revision then null else last_error_code end,
           updated_by = v_uid
     where id;
  elsif p_revision >= v_sync.synced_revision then
    update public.kb_sync set last_error_code = p_error, updated_by = v_uid where id;
  end if;

  perform private.log_activity('account', v_uid, 'admin', null, 'kb.synced', 'kb_sync', p_revision::text,
                               jsonb_build_object('revision', p_revision, 'ok', p_error is null, 'error_code', p_error));
end
$$;

revoke all on function app.kb_save_draft(uuid, jsonb) from public;
revoke all on function app.kb_new_version(uuid) from public;
revoke all on function app.kb_discard_draft(uuid) from public;
revoke all on function app.kb_publish(uuid) from public;
revoke all on function app.kb_retire(uuid) from public;
revoke all on function app.kb_mark_synced(bigint, text) from public;
grant execute on function app.kb_save_draft(uuid, jsonb) to authenticated;
grant execute on function app.kb_new_version(uuid) to authenticated;
grant execute on function app.kb_discard_draft(uuid) to authenticated;
grant execute on function app.kb_publish(uuid) to authenticated;
grant execute on function app.kb_retire(uuid) to authenticated;
grant execute on function app.kb_mark_synced(bigint, text) to authenticated;
