create schema if not exists dispatcher_private;
revoke all on schema dispatcher_private from public, anon, authenticated;
create table if not exists dispatcher_private.settings (id integer primary key check (id=1), secret_hash text not null);
create table if not exists dispatcher_private.state (id integer primary key check (id=1), version bigint not null, data jsonb not null);
alter table dispatcher_private.settings enable row level security;
alter table dispatcher_private.state enable row level security;
insert into dispatcher_private.settings values (1,'REPLACE_WITH_SHA256_OF_DISPATCHER_STORAGE_SECRET') on conflict(id) do nothing;
insert into dispatcher_private.state values (1,0,'{}'::jsonb) on conflict(id) do nothing;
create or replace function public.dispatcher_read_v1(p_secret text) returns jsonb language plpgsql security definer set search_path='' as $$
begin
 if p_secret is null or not exists(select 1 from dispatcher_private.settings where id=1 and secret_hash=encode(sha256(convert_to(p_secret,'UTF8')),'hex')) then raise exception 'unauthorized' using errcode='42501'; end if;
 return (select jsonb_build_object('version',version,'data',data) from dispatcher_private.state where id=1);
end $$;
create or replace function public.dispatcher_write_v1(p_secret text,p_version bigint,p_data jsonb) returns boolean language plpgsql security definer set search_path='' as $$
begin
 if p_secret is null or not exists(select 1 from dispatcher_private.settings where id=1 and secret_hash=encode(sha256(convert_to(p_secret,'UTF8')),'hex')) then raise exception 'unauthorized' using errcode='42501'; end if;
 if jsonb_typeof(p_data) <> 'object' then raise exception 'invalid data'; end if;
 update dispatcher_private.state set data=p_data,version=version+1 where id=1 and version=p_version;
 return found;
end $$;
revoke all on function public.dispatcher_read_v1(text) from public,authenticated;
revoke all on function public.dispatcher_write_v1(text,bigint,jsonb) from public,authenticated;
grant execute on function public.dispatcher_read_v1(text) to anon;
grant execute on function public.dispatcher_write_v1(text,bigint,jsonb) to anon;
