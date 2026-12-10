create table if not exists public.daily_strategy_approval (
 brief_day date primary key,
 run_id text not null,
 topic_id integer not null check (topic_id between 1 and 3),
 status text not null default 'claimed' check (status in ('claimed','sent')),
 claimed_at timestamptz not null default now()
);
alter table public.daily_strategy_approval enable row level security;
revoke all on public.daily_strategy_approval from anon, authenticated;
grant select, insert, update on public.daily_strategy_approval to service_role;

    
