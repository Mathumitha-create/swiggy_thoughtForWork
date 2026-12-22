links = dict(
    campuses="",
    users="",
    students="users campuses",
    restaurants="campuses users",
    menu_items="restaurants",
    food_requests="students campuses",
    demand_clusters="campuses",
    cluster_members="students demand_clusters food_requests",
    restaurant_offers="restaurants demand_clusters",
    offer_acceptances="restaurant_offers students",
    carts="students menu_items",
    delivery_batches="restaurants users",
    orders="students restaurants restaurant_offers delivery_batches",
    order_items="orders menu_items",
    payments="students orders",
    delivery_status_logs="delivery_batches users",
    notifications="users",
    reviews="orders students",
    profiles="users",
    addresses="students campuses",
    pickup_points="campuses",
    offer_items="restaurant_offers menu_items",
    cart_items="carts menu_items",
    group_carts="students restaurant_offers",
    pickup_verifications="orders users",
    order_status_history="orders",
    image_cache="",
    events="",
)


def schema(pg):
    if pg:
        yield "create extension if not exists vector"
    for t, refs in links.items():
        cols = [
            "id text primary key",
            "created_at timestamptz default current_timestamp",
            "data jsonb not null",
        ]
        if t == "image_cache":
            cols.append("asset bytea")
        for ref in refs.split():
            optional = (t, ref) in [
                ("restaurants", "users"),
                ("orders", "restaurant_offers"),
                ("orders", "delivery_batches"),
                ("order_items", "menu_items"),
                ("delivery_batches", "users"),
                ("payments", "orders"),
            ]
            cols.append(
                f"{ref}_id text references {ref}(id)"
                + ("" if optional else " not null")
            )
        if t in ("offer_items", "cart_items", "group_carts"):
            cols.append("unique(" + ",".join(r + "_id" for r in refs.split()) + ")")
        if t == "profiles":
            cols.append("unique(users_id)")
        if pg and t == "demand_clusters":
            cols.append("embedding vector(1536)")
        if t in ("cluster_members", "offer_acceptances", "carts"):
            cols.append("unique(" + ",".join(r + "_id" for r in refs.split()[:2]) + ")")
        if t in ("reviews", "pickup_verifications"):
            cols.append("unique(orders_id)")
        yield f"create table if not exists {t} ({','.join(cols)})"
        for ref in refs.split():
            yield f"create index if not exists idx_{t}_{ref} on {t}({ref}_id)"
        if pg:
            yield f"alter table {t} enable row level security"
            yield f"revoke all on {t} from anon, authenticated"
    if pg:
        yield "create or replace view demand_members with (security_invoker=true) as select * from cluster_members"
        for table, owner in dict(
            profiles="users",
            addresses="students",
            carts="students",
            group_carts="students",
            notifications="users",
            food_requests="students",
            cluster_members="students",
            offer_acceptances="students",
            payments="students",
            orders="students",
        ).items():
            yield f"grant select on {table} to authenticated"
            yield f"drop policy if exists own_records on {table}"
            yield f"create policy own_records on {table} for select to authenticated using ({owner}_id=auth.uid()::text)"
        for t in ("order_items", "order_status_history"):
            yield f"grant select on {t} to authenticated"
            yield f"drop policy if exists own_order on {t}"
            yield f"create policy own_order on {t} for select to authenticated using (exists(select 1 from orders o where o.id=orders_id and o.students_id=auth.uid()::text))"
        yield "grant select on restaurants, menu_items to authenticated"
        yield "drop policy if exists own_kitchen on restaurants"
        yield "create policy own_kitchen on restaurants for select to authenticated using (users_id=auth.uid()::text and auth.jwt()->'app_metadata'->>'role'='restaurant')"
        for table in ("menu_items",):
            yield f"drop policy if exists kitchen_records on {table}"
            yield f"create policy kitchen_records on {table} for select to authenticated using (exists(select 1 from restaurants r where r.id=restaurants_id and r.users_id=auth.uid()::text))"
        yield "grant select on events to authenticated"
        yield "drop policy if exists sync on events"
        yield "create policy sync on events for select to authenticated using (true)"
        yield "do $$ begin if not exists(select 1 from pg_publication_tables where pubname='supabase_realtime' and tablename='events' and schemaname='public') then alter publication supabase_realtime add table events; end if; end $$"


if __name__ == "__main__":
    print(";\n".join(schema(True)) + ";")
