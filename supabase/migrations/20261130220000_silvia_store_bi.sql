begin;

-- The existing access RPC and MFA allowlist remain the authentication perimeter.
-- The BI schema is private. Database roles used by the browser receive no direct grants.
create schema if not exists silvia_bi;
revoke all on schema silvia_bi from public, anon, authenticated;

create table silvia_bi.stores (
  id uuid primary key default gen_random_uuid(),
  name text not null check (length(name) between 1 and 120),
  timezone text not null default 'America/Sao_Paulo' check (timezone = 'America/Sao_Paulo')
);

create table silvia_bi.store_members (
  store_id uuid not null references silvia_bi.stores on delete cascade,
  user_id uuid not null references silvia_private.members(user_id) on delete cascade,
  role text not null check (role in ('owner', 'operator', 'viewer')),
  primary key (store_id, user_id)
);
create index store_members_by_user on silvia_bi.store_members (user_id, store_id);

create table silvia_bi.import_batches (
  store_id uuid not null references silvia_bi.stores,
  id uuid not null default gen_random_uuid(),
  sha256 text not null check (sha256 ~ '^[a-f0-9]{64}$'),
  source text not null check (length(source) between 1 and 120),
  format text not null check (format in ('items','payments','receipts','products','stock','finance','nfe')),
  accepted_count integer not null check (accepted_count >= 0),
  actor uuid references auth.users on delete set null,
  created_at timestamptz not null default now(),
  reversed_at timestamptz check (reversed_at >= created_at),
  primary key (store_id, id)
);
create unique index import_batches_active_hash on silvia_bi.import_batches(store_id, sha256) where reversed_at is null;
create index import_batches_timeline on silvia_bi.import_batches(store_id, created_at desc);

create table silvia_bi.import_errors (
  store_id uuid not null,
  batch_id uuid not null,
  id bigint generated always as identity,
  source_row integer check (source_row > 0),
  code text not null,
  primary key (store_id, id),
  foreign key (store_id, batch_id) references silvia_bi.import_batches
);
create index import_errors_by_batch on silvia_bi.import_errors(store_id, batch_id);

create table silvia_bi.product_categories (
  store_id uuid not null references silvia_bi.stores,
  id uuid not null default gen_random_uuid(),
  name text not null,
  primary key (store_id, id),
  unique (store_id, name)
);

create table silvia_bi.products (
  store_id uuid not null references silvia_bi.stores,
  id uuid not null default gen_random_uuid(),
  sku text not null,
  name text not null,
  category_id uuid,
  minimum_stock numeric(15,4) check (minimum_stock >= 0),
  primary key (store_id, id),
  unique (store_id, sku),
  foreign key (store_id, category_id) references silvia_bi.product_categories
);

create table silvia_bi.suppliers (
  store_id uuid not null references silvia_bi.stores,
  id uuid not null default gen_random_uuid(),
  source_key text not null,
  trade_name text not null,
  primary key (store_id, id),
  unique (store_id, source_key)
);

create table silvia_bi.purchases (
  store_id uuid not null references silvia_bi.stores,
  id uuid not null default gen_random_uuid(),
  supplier_id uuid,
  batch_id uuid,
  source_key text not null,
  issued_on date not null,
  primary key (store_id, id),
  unique (store_id, source_key),
  foreign key (store_id, supplier_id) references silvia_bi.suppliers,
  foreign key (store_id, batch_id) references silvia_bi.import_batches
);

create table silvia_bi.purchase_items (
  store_id uuid not null,
  id uuid not null default gen_random_uuid(),
  purchase_id uuid not null,
  product_id uuid not null,
  source_line text not null,
  quantity numeric(15,4) not null check (quantity > 0),
  acquisition_cost numeric(16,2) check (acquisition_cost >= 0),
  primary key (store_id, id),
  unique (store_id, purchase_id, source_line),
  foreign key (store_id, purchase_id) references silvia_bi.purchases,
  foreign key (store_id, product_id) references silvia_bi.products
);

create table silvia_bi.sales (
  store_id uuid not null references silvia_bi.stores,
  id uuid not null default gen_random_uuid(),
  source text not null,
  source_key text not null,
  sold_on date not null,
  sold_at timestamptz,
  status text not null check (status in ('valid','canceled','return')),
  primary key (store_id, id),
  unique (store_id, source, source_key)
);
create index sales_by_day on silvia_bi.sales (store_id, sold_on);

create table silvia_bi.sale_items (
  store_id uuid not null,
  id uuid not null default gen_random_uuid(),
  sale_id uuid not null,
  product_id uuid,
  batch_id uuid,
  source_line text not null,
  quantity numeric(15,4) not null check (quantity > 0),
  gross numeric(16,2) not null check (gross >= 0),
  discount numeric(16,2) check (discount between 0 and gross),
  commercial_net numeric(16,2) check (commercial_net between 0 and gross),
  historical_cost numeric(16,2) check (historical_cost >= 0),
  variable_expenses numeric(16,2) check (variable_expenses >= 0),
  primary key (store_id, id),
  unique (store_id, sale_id, source_line),
  check (discount is null or commercial_net is null or gross - discount = commercial_net),
  foreign key (store_id, sale_id) references silvia_bi.sales,
  foreign key (store_id, product_id) references silvia_bi.products,
  foreign key (store_id, batch_id) references silvia_bi.import_batches
);
create index sale_items_by_product on silvia_bi.sale_items (store_id, product_id);

create table silvia_bi.payment_methods (
  store_id uuid not null references silvia_bi.stores,
  id uuid not null default gen_random_uuid(),
  name text not null,
  primary key (store_id, id),
  unique (store_id, name)
);

create table silvia_bi.sale_payments (
  store_id uuid not null,
  id uuid not null default gen_random_uuid(),
  sale_id uuid,
  method_id uuid not null,
  batch_id uuid,
  source text not null,
  source_key text not null,
  paid_on date,
  gross numeric(16,2) not null check (gross >= 0),
  fee numeric(16,2) check (fee >= 0),
  fee_base numeric(16,2) check (fee_base between 0 and gross),
  expected_net numeric(16,2) check (expected_net >= 0),
  primary key (store_id, id),
  unique (store_id, source, source_key),
  foreign key (store_id, sale_id) references silvia_bi.sales,
  foreign key (store_id, method_id) references silvia_bi.payment_methods,
  foreign key (store_id, batch_id) references silvia_bi.import_batches
);
create index sale_payments_by_day on silvia_bi.sale_payments (store_id, paid_on);
create index sale_payments_by_sale on silvia_bi.sale_payments (store_id, sale_id);

create table silvia_bi.receivables (
  store_id uuid not null references silvia_bi.stores,
  id uuid not null default gen_random_uuid(),
  payment_id uuid,
  method_id uuid,
  batch_id uuid,
  source text not null,
  source_key text not null,
  expected_on date,
  expected numeric(16,2) check (expected >= 0),
  confirmed_on date,
  confirmed numeric(16,2),
  primary key (store_id, id),
  unique (store_id, source, source_key),
  check ((expected_on is not null and expected is not null) or (confirmed_on is not null and confirmed is not null)),
  foreign key (store_id, payment_id) references silvia_bi.sale_payments,
  foreign key (store_id, method_id) references silvia_bi.payment_methods,
  foreign key (store_id, batch_id) references silvia_bi.import_batches
);
create index receivables_expected_on on silvia_bi.receivables (store_id, expected_on);
create index receivables_confirmed_on on silvia_bi.receivables (store_id, confirmed_on);

create table silvia_bi.financial_transactions (
  store_id uuid not null references silvia_bi.stores,
  id uuid not null default gen_random_uuid(),
  batch_id uuid,
  receivable_id uuid,
  source text not null,
  source_key text not null,
  booked_on date not null,
  amount numeric(16,2) not null,
  primary key (store_id, id),
  unique (store_id, source, source_key),
  foreign key (store_id, batch_id) references silvia_bi.import_batches,
  foreign key (store_id, receivable_id) references silvia_bi.receivables
);
create index financial_transactions_by_day on silvia_bi.financial_transactions (store_id, booked_on);

create table silvia_bi.inventory_movements (
  store_id uuid not null,
  id uuid not null default gen_random_uuid(),
  product_id uuid not null,
  purchase_item_id uuid,
  sale_item_id uuid,
  batch_id uuid,
  source_key text not null,
  moved_at timestamptz not null,
  kind text not null check (kind in ('purchase','sale','adjustment','loss','return')),
  quantity_delta numeric(15,4) not null check (quantity_delta <> 0),
  total_cost numeric(16,2) check (total_cost >= 0),
  primary key (store_id, id),
  unique (store_id, source_key),
  check (kind <> 'purchase' or purchase_item_id is not null),
  check (kind <> 'sale' or sale_item_id is not null),
  foreign key (store_id, product_id) references silvia_bi.products,
  foreign key (store_id, purchase_item_id) references silvia_bi.purchase_items,
  foreign key (store_id, sale_item_id) references silvia_bi.sale_items,
  foreign key (store_id, batch_id) references silvia_bi.import_batches
);
create index inventory_movements_by_product on silvia_bi.inventory_movements (store_id, product_id, moved_at);

create table silvia_bi.inventory_balances (
  store_id uuid not null,
  product_id uuid not null,
  as_of date not null,
  batch_id uuid,
  quantity numeric(15,4) not null,
  value numeric(16,2),
  primary key (store_id, product_id, as_of),
  foreign key (store_id, product_id) references silvia_bi.products,
  foreign key (store_id, batch_id) references silvia_bi.import_batches
);

create table silvia_bi.product_cost_history (
  store_id uuid not null,
  product_id uuid not null,
  movement_id uuid not null,
  effective_at timestamptz not null,
  average_unit_cost numeric(18,6) not null check (average_unit_cost >= 0),
  primary key (store_id, product_id, movement_id),
  foreign key (store_id, product_id) references silvia_bi.products,
  foreign key (store_id, movement_id) references silvia_bi.inventory_movements
);
create index product_cost_by_date on silvia_bi.product_cost_history (store_id, product_id, effective_at desc);

create table silvia_bi.goals (
  store_id uuid not null references silvia_bi.stores,
  month_start date not null check (extract(day from month_start) = 1),
  metric text not null check (metric in ('revenue','ticket','ipc','coupons','contribution','profit')),
  target numeric(18,6) not null check (target > 0),
  primary key (store_id, month_start, metric)
);

create table silvia_bi.ai_diagnostics (
  store_id uuid not null references silvia_bi.stores,
  id uuid not null default gen_random_uuid(),
  created_at timestamptz not null default now(),
  period_start date not null,
  period_end date not null check (period_end >= period_start),
  aggregate_inputs jsonb not null check (jsonb_typeof(aggregate_inputs) = 'object'),
  diagnosis jsonb not null check (jsonb_typeof(diagnosis) = 'object'),
  primary key (store_id, id)
);

create table silvia_bi.action_plans (
  store_id uuid not null references silvia_bi.stores,
  id uuid not null default gen_random_uuid(),
  diagnosis_id uuid,
  priority text not null check (priority in ('alta','media','baixa')),
  action text not null,
  done_at timestamptz,
  primary key (store_id, id),
  foreign key (store_id, diagnosis_id) references silvia_bi.ai_diagnostics
);

create table silvia_bi.marketing_campaigns (
  store_id uuid not null references silvia_bi.stores,
  id uuid not null default gen_random_uuid(),
  title text not null,
  starts_on date,
  ends_on date check (ends_on is null or starts_on <= ends_on),
  primary key (store_id, id)
);

create table silvia_bi.audit_logs (
  store_id uuid not null references silvia_bi.stores,
  id bigint generated always as identity,
  actor uuid references auth.users on delete set null,
  happened_at timestamptz not null default now(),
  resource text not null,
  operation text not null check (operation in ('INSERT','UPDATE','DELETE')),
  resource_id text,
  primary key (store_id, id)
);

create function silvia_bi.can_read_store(target uuid)
returns boolean language sql stable security definer
set search_path = ''
as $$
  select public.silvia_store_access() = 2 and exists (
    select 1 from silvia_bi.store_members where store_id = target and user_id = (select auth.uid())
  );
$$;

create function silvia_bi.audit_change()
returns trigger language plpgsql security definer
set search_path = ''
as $$
declare
  payload jsonb;
begin
  payload := case when TG_OP = 'DELETE' then to_jsonb(OLD) else to_jsonb(NEW) end;
  insert into silvia_bi.audit_logs (store_id, actor, resource, operation, resource_id)
  values ((payload->>'store_id')::uuid, auth.uid(), TG_TABLE_NAME, TG_OP,
    coalesce(payload->>'id', payload->>'user_id', payload->>'month_start'));
  return null;
end;
$$;

do $$
declare item text;
begin
  foreach item in array array[
    'stores','store_members','import_batches','import_errors','product_categories','products','suppliers',
    'purchases','purchase_items','sales','sale_items','payment_methods','sale_payments','receivables',
    'financial_transactions','inventory_movements','inventory_balances','product_cost_history','goals',
    'ai_diagnostics','action_plans','marketing_campaigns','audit_logs'
  ] loop
    execute format('alter table silvia_bi.%I enable row level security', item);
    execute format('create policy read_store on silvia_bi.%I for select to authenticated using (silvia_bi.can_read_store(%I))',
      item, case when item = 'stores' then 'id' else 'store_id' end);
  end loop;
  foreach item in array array[
    'store_members','import_batches','sale_items','sale_payments','receivables','inventory_movements',
    'product_cost_history','goals','ai_diagnostics','action_plans'
  ] loop
    execute format('create trigger audit_write after insert or update or delete on silvia_bi.%I
      for each row execute function silvia_bi.audit_change()', item);
  end loop;
end;
$$;

revoke all on all tables in schema silvia_bi from public, anon, authenticated;
revoke all on all sequences in schema silvia_bi from public, anon, authenticated;
revoke all on all functions in schema silvia_bi from public, anon, authenticated;

commit;
