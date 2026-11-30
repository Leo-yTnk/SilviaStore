begin;

create schema if not exists silvia_private;
revoke all on schema silvia_private from public, anon, authenticated;

create table if not exists silvia_private.members (
  slot smallint primary key check (slot in (1, 2)),
  user_id uuid not null unique references auth.users (id) on delete cascade
);

alter table silvia_private.members enable row level security;
revoke all on silvia_private.members from public, anon, authenticated;

-- PostgREST verifies the JWT before this function reads its claims.
create or replace function public.silvia_store_access()
returns integer
language sql
stable
security definer
set search_path = ''
as $$
  select coalesce((
    select case
      when (select auth.jwt() ->> 'aal') = 'aal2'
        and session.aal = 'aal2'
        and exists (
          select 1 from auth.mfa_factors as factor
          where factor.user_id = member.user_id
            and factor.status = 'verified'
            and factor.factor_type = 'totp'
        ) then 2
      else 1
    end
    from silvia_private.members as member
    join auth.sessions as session on session.user_id = member.user_id
    where member.user_id = (select auth.uid())
      and session.id::text = (select auth.jwt() ->> 'session_id')
      and (session.not_after is null or session.not_after > now())
  ), 0);
$$;

revoke execute on function public.silvia_store_access() from public, anon;
grant execute on function public.silvia_store_access() to authenticated;

commit;
