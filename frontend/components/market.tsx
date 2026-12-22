import { FoodImage } from "./food-image";
import { useState } from "react";
import { MapPin, LoaderCircle, CheckCircle2 } from "lucide-react";
type Row = Record<string, any>;
type Props = {
  s: Row;
  form: Row;
  call: (path: string, data?: Row) => Promise<any>;
  act: (a: string, d: Row, addedFrom?: HTMLElement) => Promise<void>;
  open: (name: string, data?: Row) => void;
  campus: string;
  refresh: () => Promise<void>;
};
const locationText = (a: Row) =>
  [a.building, a.room, a.street, a.city, a.pin].join(", ");
export function Checkout({ s, form, call, act, campus, refresh }: Props) {
  const [edit, change] = useState<Row | null>(null),
    [selected, pick] = useState(form.address || s.profile.address || ""),
    [point, place] = useState(form.point || "Delivery"),
    [error, fail] = useState(""),
    [review, set] = useState<Row>(),
    [method, choose] = useState("UPI"),
    [busy, wait] = useState(false);
  const current = s.addresses.find((a: Row) => a.id === selected);
  async function run(action: () => Promise<void>) {
    if (busy) return;
    wait(true);
    fail("");
    try {
      await action();
    } catch (e: any) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  const mutate = async (a: string, d: Row) => {
    await call("/action/" + a, d);
    await refresh();
  };
  const labels: Record<string, string> = {
    name: "Full name",
    mobile: "Mobile number",
    building: "Hostel or building",
    room: "Room or pickup point",
    street: "Street address",
    city: "City",
    pin: "PIN code",
    instructions: "Instructions (optional)",
  };
  function locate() {
    if (!navigator.geolocation) {
      fail("Location unavailable. Enter the address manually.");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      ({ coords }) =>
        change(
          (a) =>
            a && {
              ...a,
              instructions: (
                (a.instructions || "") +
                " GPS " +
                coords.latitude.toFixed(5) +
                ", " +
                coords.longitude.toFixed(5)
              ).trim(),
            },
        ),
      () => fail("Location unavailable. Enter the address manually."),
    );
  }
  const payload = { id: form.id, address: selected, point };
  const fieldError = error && (
    <p role="alert" className="text-red-700 mt-3">
      {error}
    </p>
  );
  if (edit)
    return (
      <form
        onSubmit={(e) => {
          e.preventDefault();
          run(async () => {
            const saved = await call("/action/address", edit);
            await refresh();
            pick(saved.id);
            change(null);
          });
        }}
      >
        <label>
          Campus
          <select
            value={edit.campuses}
            onChange={(e) => change({ ...edit, campuses: e.target.value })}
          >
            {s.campuses.map((x: Row) => (
              <option key={x.id}>{x.id}</option>
            ))}
          </select>
        </label>
        {Object.entries(labels).map(([k, v]) => (
          <label key={k}>
            {v}
            <input
              required={k !== "instructions"}
              maxLength={k === "instructions" ? 300 : 120}
              inputMode={["mobile", "pin"].includes(k) ? "numeric" : "text"}
              pattern={
                k === "mobile"
                  ? "[6-9][0-9]{9}"
                  : k === "pin"
                    ? "[1-9][0-9]{5}"
                    : undefined
              }
              value={edit[k] || ""}
              onChange={(e) => change({ ...edit, [k]: e.target.value })}
            />
          </label>
        ))}
        <button type="button" className="line" onClick={locate}>
          <MapPin size={18} /> Include my coordinates
        </button>
        {fieldError}
        <button className="primary" disabled={busy}>
          Save address
        </button>
        <button type="button" className="outline" onClick={() => change(null)}>
          Cancel
        </button>
      </form>
    );
  if (review)
    return (
      <>
        <strong>Final review · Demo payment</strong>
        <div className="mealPhotos">
          {form.id ? (
            <FoodImage
              item={s.offers.find((o: Row) => o.id === form.id) || review}
            />
          ) : (
            s.items
              .filter((m: Row) => review.items.some((x: Row) => x.id === m.id))
              .map((m: Row) => <FoodImage key={m.id} item={m} />)
          )}
        </div>
        <h3>{review.food}</h3>
        <p>
          {review.address.name} · {review.address.mobile}
        </p>
        <p>
          {review.point} · {locationText(review.address)}
        </p>
        <p>
          {review.campuses} · Estimated {review.eta} min after confirmation
        </p>
        <div className="line">
          Subtotal <b>₹{review.subtotal}</b>
        </div>
        <div className="line">
          Fulfilment {form.id ? "(included)" : ""}
          <b>₹{review.fee}</b>
        </div>
        <h3 className="line">
          Total <b>₹{review.price}</b>
        </h3>
        <p>No money will be charged. Never enter banking details.</p>
        <label>
          Demo method
          <select value={method} onChange={(e) => choose(e.target.value)}>
            <option>UPI</option>
            <option>Card</option>
          </select>
        </label>
        {fieldError}
        <button
          className="primary"
          disabled={busy}
          onClick={() =>
            run(async () => {
              await new Promise((r) => setTimeout(r, 700));
              await act("checkout", {
                ...payload,
                method,
                revision: review.revision,
                nonce: review.nonce,
              });
            })
          }
        >
          {busy ? (
            <>
              <LoaderCircle className="animate-spin" /> Processing
            </>
          ) : (
            "Pay ₹" + review.price + " · Demo"
          )}
        </button>
        <button
          className="outline"
          disabled={busy}
          onClick={() => set(undefined)}
        >
          Back to address
        </button>
      </>
    );
  return (
    <>
      {!form.manage && <p>Choose a contact address for this order.</p>}
      {s.addresses.map((a: Row) => (
        <div key={a.id} className="box">
          <button
            className="text-left"
            onClick={() =>
              run(async () => {
                await mutate("selectAddress", { id: a.id });
                pick(a.id);
              })
            }
          >
            {selected === a.id && (
              <CheckCircle2 className="shrink-0" color="green" />
            )}
            {a.name} · {a.mobile}
          </button>
          <p>
            {a.campuses} · {locationText(a)}
          </p>
          <div className="line">
            <button onClick={() => change(a)}>Edit</button>
            <button
              onClick={() =>
                run(async () => {
                  await mutate("deleteAddress", { id: a.id });
                  if (selected === a.id) pick("");
                })
              }
            >
              Delete
            </button>
          </div>
        </div>
      ))}
      <button className="outline" onClick={() => change({ campuses: campus })}>
        Add address
      </button>
      {!form.manage && !form.id && (
        <label>
          Fulfilment
          <select value={point} onChange={(e) => place(e.target.value)}>
            <option>Delivery</option>
            {s.points
              .filter((x: Row) => x.campuses === (current?.campuses || campus))
              .map((x: Row) => (
                <option key={x.id}>{x.label}</option>
              ))}
          </select>
        </label>
      )}
      {fieldError}
      {!form.manage && (
        <button
          className="primary"
          disabled={busy || !current}
          onClick={() =>
            run(async () =>
              set({
                ...(await call("/action/quote", payload)),
                nonce: crypto.randomUUID(),
              }),
            )
          }
        >
          Review order
        </button>
      )}
    </>
  );
}
export function ClusterDetails({ c }: { c: Row }) {
  return (
    <details>
      <summary>
        {c.point} · {c.volume} meals
      </summary>
      <p>
        {c.status} · By {String(c.hour).padStart(2, "0")}:
        {String(c.minute || 0).padStart(2, "0")} · closes{" "}
        {new Date(c.expires * 1000).toLocaleString()}
      </p>
      <p>
        Budgets{" "}
        {Object.entries(c.budgets)
          .map(([k, v]) => "₹" + k + " × " + v)
          .join(", ")}
      </p>
      <p>{Object.keys(c.preferences).join(", ")}</p>
      {c.allergy && <p>Restrictions · {c.allergy}</p>}
    </details>
  );
}
export function Concierge({ s, call, act, form, open, campus }: Props) {
  const [d, edit] = useState<Row>({
    diet: "Veg",
    budget: 100,
    hour: 19,
    minute: 0,
    point: "Hostel gate",
    quantity: 1,
    allergy: "",
    cuisine: "",
    ingredients: "",
    notes: "",
    ...form,
    campuses: campus,
  });
  const [result, set] = useState<Row>(),
    [loading, wait] = useState(false),
    [error, fail] = useState(""),
    [addresses, save] = useState<Row[]>([]),
    [sides, saveSides] = useState<Row[]>([]),
    [location, setLocation] = useState(""),
    [side, setSide] = useState(""),
    [live, show] = useState<Row[]>(),
    [text, type] = useState("");
  function update(k: string, v: any) {
    edit({ ...d, [k]: v });
    set(undefined);
    show(undefined);
    fail("");
  }
  async function run(fn: () => Promise<void>) {
    wait(true);
    fail("");
    try {
      await fn();
    } catch (e: any) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  async function review() {
    set(await call("/action/plan", d));
    if (s.liveDiscovery) {
      const status = await call("/swiggy/status");
      if (!status.connected) {
        fail(
          "Connect Swiggy from the homepage for live search. Showing the campus catalog.",
        );
        return;
      }
      save((await call("/swiggy/addresses")).addresses);
    }
  }
  const fits = (x: Row) =>
    x.inStock === 1 &&
    typeof x.price === "number" &&
    x.price * d.quantity <= d.budget &&
    !d.allergy;
  const matches = (live || []).filter(
    (x) => fits(x) && x.isVeg === (d.diet === "Veg"),
  );
  const pairs = matches
    .flatMap((x) =>
      sides
        .filter(
          (y) =>
            fits(y) &&
            y.isVeg === true &&
            x.restaurant_id &&
            x.restaurant_id === y.restaurant_id &&
            x.menu_item_id !== y.menu_item_id &&
            (x.price + y.price) * d.quantity <= d.budget &&
            !x.hasVariants &&
            !y.hasVariants &&
            !x.hasAddons &&
            !y.hasAddons,
        )
        .map((y) => ({ x, y, total: (x.price + y.price) * d.quantity })),
    )
    .sort((a, b) => a.total - b.total);
  const fields: Record<string, string> = {
    food: "Meal",
    cuisine: "Cuisine",
    ingredients: "Key ingredients",
    diet: "Diet",
    allergy: "Allergies & restrictions",
    notes: "Sides or special requests",
    quantity: "Portions",
    budget: "Total budget ₹",
    hour: "Deadline hour (0–23)",
    minute: "Minute",
    point: "Delivery or pickup",
  };
  return (
    <>
      <p>
        {s.ai ? "Gemini" : "Local parser"} · {campus}
      </p>
      {d.text && <p className="bubble">{d.text}</p>}
      {!result ? (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            run(review);
          }}
        >
          <div className="grid grid-cols-2 gap-x-3">
            {Object.entries(fields).map(([k, label]) => (
              <label
                key={k}
                className={
                  ["notes", "allergy", "point", "food"].includes(k)
                    ? "col-span-2"
                    : ""
                }
              >
                {label}
                {["point", "diet"].includes(k) ? (
                  <select
                    value={d[k]}
                    onChange={(e) => update(k, e.target.value)}
                  >
                    {(k === "diet"
                      ? ["Veg", "Non-veg"]
                      : [
                          "Delivery",
                          ...s.points
                            .filter((p: Row) => p.campuses === campus)
                            .map((p: Row) => p.label),
                        ]
                    ).map((p: string) => (
                      <option key={p}>{p}</option>
                    ))}
                  </select>
                ) : (
                  <input
                    required={[
                      "quantity",
                      "minute",
                      "hour",
                      "food",
                      "budget",
                    ].includes(k)}
                    type={
                      ["quantity", "minute", "hour", "budget"].includes(k)
                        ? "number"
                        : "text"
                    }
                    value={d[k] ?? ""}
                    onChange={(e) => update(k, e.target.value)}
                  />
                )}
              </label>
            ))}
          </div>
          <details>
            <summary>Refine in your own words</summary>
            <textarea
              value={text}
              onChange={(e) => type(e.target.value)}
              placeholder="Make that two portions before 6 PM"
            />
            <button
              type="button"
              className="outline"
              disabled={!text || loading}
              onClick={() =>
                run(async () => {
                  const prompt = (d.text || d.food) + ". " + text;
                  edit({
                    ...d,
                    ...(await call("/action/parse", { text: prompt })),
                    text: prompt,
                  });
                  type("");
                })
              }
            >
              Update request
            </button>
          </details>
          <button className="primary" disabled={loading}>
            Find meals & demand
          </button>
        </form>
      ) : (
        <>
          <h3>
            {d.quantity} × {d.food} · ₹{d.budget} max
          </h3>
          <button className="line" onClick={() => set(undefined)}>
            Edit preferences
          </button>
          {addresses.length > 0 && (
            <label>
              Search Swiggy at
              <select
                defaultValue=""
                onChange={(e) => {
                  const addressId = e.target.value;
                  setLocation(addressId);
                  saveSides([]);
                  show(undefined);
                  if (addressId)
                    run(async () =>
                      show(
                        (
                          await call("/swiggy/dishes", {
                            addressId,
                            query: d.food,
                          })
                        ).items,
                      ),
                    );
                }}
              >
                <option value="">Choose saved address</option>
                {addresses.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.label}
                  </option>
                ))}
              </select>
            </label>
          )}
          {live && (
            <>
              <p>
                Live Swiggy · Discovery only. Charges and delivery time
                unverified.
              </p>
              {matches.length > 0 && (
                <>
                  <label>
                    Search for a side at the same restaurant
                    <input
                      value={side}
                      placeholder="Cold drink"
                      onChange={(e) => {
                        setSide(e.target.value);
                        saveSides([]);
                      }}
                    />
                  </label>
                  <button
                    className="outline"
                    disabled={!side.trim() || loading}
                    onClick={() =>
                      run(async () =>
                        saveSides(
                          (
                            await call("/swiggy/dishes", {
                              addressId: location,
                              query: side,
                            })
                          ).items,
                        ),
                      )
                    }
                  >
                    Find combinations
                  </button>
                  {pairs.slice(0, 4).map(({ x, y, total }, i) => (
                    <div className="bubble" key={i}>
                      <div className="mealPhotos">
                        <FoodImage item={x} />
                        <FoodImage item={y} />
                      </div>
                      {x.restaurant_name} · {d.quantity} × ({x.name} ₹{x.price}{" "}
                      + {y.name} ₹{y.price})<br />
                      Base ₹{total} · ₹{d.budget - total} left for unverified
                      charges
                    </div>
                  ))}
                  {sides.length > 0 && !pairs.length && (
                    <p>
                      No same-restaurant pair with verified base prices fits.
                      Try a group request.
                    </p>
                  )}
                </>
              )}
              {matches.map((x, j) => (
                <details key={j}>
                  <summary>
                    <FoodImage item={x} size="thumb" />
                    {x.name} · ₹{x.price} base
                  </summary>
                  <p>
                    {x.restaurant_name} · {x.priceModel || "Base price"}
                  </p>
                  {[
                    ...(x.variantsV2 || []).flatMap((g: Row) => g.variations),
                    ...(x.variations || []),
                    ...(x.addons || []).flatMap((g: Row) => g.choices),
                  ]
                    .filter((v: Row) => v.inStock !== 0)
                    .map((v: Row, i: number) => (
                      <p key={i}>
                        {v.name} {v.price != null ? "₹" + v.price : ""}
                      </p>
                    ))}
                </details>
              ))}
              {!matches.length && <p>No verified in-stock base matches.</p>}
            </>
          )}
          <strong>{s.demo ? "Demo campus catalog" : "Campus partners"}</strong>
          {d.allergy && (
            <p>
              Ingredient safety is unverified. Confirm restrictions with a
              partner before ordering.
            </p>
          )}
          {result.meals.map((m: Row, j: number) => (
            <div className="box" key={j}>
              <div className="mealPhotos">
                {m.ids.map((id: string) => (
                  <FoodImage
                    key={id}
                    item={s.items.find((x: Row) => x.id === id) || m}
                  />
                ))}
              </div>
              <b>
                {m.exact ? "Exact dish" : "Alternative"} · {m.shop}
              </b>
              <h3>
                {m.quantity} × {m.food}
              </h3>
              <p>
                ₹{m.total - m.fee} + ₹{m.fee} fulfilment · {m.eta} min estimate
              </p>
              <p>
                Fits your portion count and leaves ₹{d.budget - m.total} in your
                budget. Confirm any extras separately.
              </p>
              <button
                className="outline"
                onClick={(e) =>
                  act("combo", { ...m, point: d.point }, e.currentTarget)
                }
              >
                Add ₹{m.total} to cart
              </button>
            </div>
          ))}
          <p className="mt-4">
            {result.cluster
              ? "Compatible campus group found."
              : result.meals.length
                ? "Prefer a group deal?"
                : "Unfulfilled request · Start a campus group."}
          </p>
          <button
            disabled={loading}
            className="primary"
            onClick={() => act("request", d)}
          >
            {d.replace
              ? "Update demand"
              : result.cluster
                ? "Join compatible demand"
                : "Create demand"}
          </button>
        </>
      )}
      {loading && <p>Checking…</p>}
      {error && <p role="alert">{error}</p>}
    </>
  );
}
