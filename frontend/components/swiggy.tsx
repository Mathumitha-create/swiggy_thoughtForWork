import { FoodImage } from "./food-image";
import { useEffect, useState } from "react";
type Row = Record<string, any>;
export function Swiggy({
  call,
  initial,
}: {
  call: (route: string, data?: Row) => Promise<any>;
  initial?: string;
}) {
  const [status, setStatus] = useState<Row>({}),
    [fallback, simulate] = useState(false),
    [error, fail] = useState(initial || ""),
    [busy, setBusy] = useState(false);
  const [addresses, save] = useState<Row>(),
    [address, select] = useState(""),
    [query, type] = useState(""),
    [results, list] = useState<Row>(),
    [menu, display] = useState<Row>(),
    [tools, show] = useState<Row[]>();
  const mock = fallback || status.mode === "mock";
  const route = (path: string) => "/swiggy/" + path + "?mock=" + mock;
  function clear() {
    save(undefined);
    select("");
    list(undefined);
    display(undefined);
    show(undefined);
    fail("");
  }
  async function run(fn: () => Promise<void>) {
    setBusy(true);
    fail("");
    try {
      await fn();
    } catch (e: any) {
      fail(e.message);
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    call("/swiggy/status")
      .then(setStatus)
      .catch((e) => fail(e.message));
  }, []);
  const search = (offset = 0) =>
    run(async () => {
      display(undefined);
      list(
        await call(route("restaurants"), {
          query: query.trim(),
          addressId: address,
          offset,
        }),
      );
    });
  const browse = (shop: Row, page = 1) =>
    run(async () =>
      display({
        ...(await call(route("menu"), {
          addressId: address,
          restaurantId: shop.id,
          page,
        })),
        shop,
        page,
      }),
    );
  return (
    <fieldset disabled={busy}>
      <strong>
        {!status.mode
          ? "Checking connection…"
          : mock
            ? "Simulated • ReverseMenu catalog"
            : "Live • Swiggy Food"}
      </strong>
      <p>Browse only. No Swiggy orders or cart changes.</p>
      {status.mode === "live" && (
        <button
          className="line"
          onClick={() => {
            clear();
            simulate(!fallback);
          }}
        >
          {mock ? "Return to Swiggy" : "Browse simulated listings"}
        </button>
      )}
      {!mock && status.mode === "live" && (
        <button
          className="outline"
          onClick={() =>
            run(async () => {
              if (status.connected) {
                await call("/swiggy/disconnect", {});
                clear();
                setStatus({ ...status, connected: false });
              } else {
                const { url } = await call("/swiggy/login", {});
                if (
                  new URL(url).searchParams.get("redirect_uri") !==
                  location.origin + "/"
                )
                  throw Error(
                    "Set SWIGGY_REDIRECT_URI to " +
                      location.origin +
                      "/ and restart the API.",
                  );
                location.assign(url);
              }
            })
          }
        >
          {status.connected ? "Disconnect Swiggy" : "Sign in with Swiggy"}
        </button>
      )}
      {(mock || status.connected) && (
        <>
          <button
            className="line"
            onClick={() =>
              run(async () =>
                show(tools ? undefined : (await call(route("tools"))).tools),
              )
            }
          >
            {tools
              ? "Hide tools"
              : mock
                ? "Show simulated tools"
                : "Discover live tools"}
          </button>
          {tools?.map((t) => (
            <p key={t.name}>
              {t.name} · {t.enabled ? "Read only" : "Blocked"}
            </p>
          ))}
          <button
            className="outline"
            onClick={() =>
              run(async () => {
                const page = (addresses?.page || 0) + 1;
                const data = await call(route("addresses") + "&page=" + page);
                save({
                  ...data,
                  page,
                  addresses: [
                    ...(addresses?.addresses || []),
                    ...data.addresses,
                  ],
                });
              })
            }
            disabled={addresses && !addresses.hasMore}
          >
            {addresses
              ? addresses.hasMore
                ? "More locations"
                : "Locations loaded"
              : mock
                ? "Choose campus"
                : "Load saved addresses"}
          </button>
          {addresses && (
            <>
              {addresses.addresses.length ? (
                <label>
                  Delivery location
                  <select
                    value={address}
                    onChange={(e) => {
                      select(e.target.value);
                      list(undefined);
                      display(undefined);
                    }}
                  >
                    <option value="">Choose a location</option>
                    {addresses.addresses.map((x: Row) => (
                      <option value={x.id} key={x.id}>
                        {x.label}
                      </option>
                    ))}
                  </select>
                </label>
              ) : (
                <p>No saved locations found.</p>
              )}
            </>
          )}
          {address && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                search();
              }}
            >
              <label>
                Restaurant or cuisine
                <input
                  value={query}
                  maxLength={150}
                  onChange={(e) => {
                    type(e.target.value);
                    list(undefined);
                    display(undefined);
                  }}
                  placeholder="Biryani"
                />
              </label>
              <button className="primary" disabled={!query.trim()}>
                Search
              </button>
            </form>
          )}
          {menu ? (
            <>
              <button className="line" onClick={() => display(undefined)}>
                ← Results
              </button>
              <FoodImage
                item={{
                  ...menu.shop,
                  image: menu.restaurantImage?.url
                    ? menu.restaurantImage
                    : menu.shop.image?.url
                      ? menu.shop.image
                      : menu.items.find((item: Row) => item.image?.url)?.image,
                }}
              />
              <h3>{menu.shop.name}</h3>
              {!menu.items.length && <p>No dishes available.</p>}
              {menu.items.map((m: Row, i: number) => (
                <div className="line" key={i}>
                  <FoodImage item={m} size="thumb" />
                  {m.food}
                  <span>{m.price != null ? "₹" + m.price : ""}</span>
                </div>
              ))}
              {menu.page > 1 && (
                <button
                  className="line"
                  onClick={() => browse(menu.shop, menu.page - 1)}
                >
                  Previous page
                </button>
              )}
              {menu.hasMore && (
                <button
                  className="line"
                  onClick={() => browse(menu.shop, menu.page + 1)}
                >
                  More dishes
                </button>
              )}
            </>
          ) : (
            results && (
              <>
                {!results.restaurants.length && <p>No restaurants found.</p>}
                {results.restaurants.map((x: Row) => (
                  <button key={x.id} className="line" onClick={() => browse(x)}>
                    <FoodImage item={x} size="thumb" />
                    {x.name} {x.areaName} →
                  </button>
                ))}
                {results.nextOffset != null && (
                  <button
                    className="outline"
                    onClick={() => search(Number(results.nextOffset))}
                  >
                    Next results
                  </button>
                )}
              </>
            )
          )}
        </>
      )}
      {busy && <p>Loading…</p>}
      {error && <p role="alert">{error}</p>}
    </fieldset>
  );
}
