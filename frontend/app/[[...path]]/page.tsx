"use client";
import {
  Assistant,
  Meal,
  tilt,
  reveal,
  flyToCart,
} from "../../components/experience";
import { FoodImage } from "../../components/food-image";
import { useEffect, useState, useRef } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Bike,
  ShieldCheck,
  GraduationCap,
  MapPin,
  ChevronDown,
  Search,
  ShoppingBag,
  Utensils,
  ClipboardList,
  Radio,
  Users,
  ArrowRight,
  ArrowLeft,
  Plus,
  Clock3,
  Star,
  SlidersHorizontal,
  ChefHat,
  Check,
  UserRound,
  Sparkles,
  House,
  Flame,
  Bell,
  Minus,
} from "lucide-react";
import {
  BarChart,
  Bar,
  ResponsiveContainer,
  XAxis,
  YAxis,
  Tooltip,
} from "recharts";
import { QRCodeSVG } from "qrcode.react";
import { Button } from "../../components/ui/button";
import { Checkout, ClusterDetails, Concierge } from "../../components/market";
import { Swiggy } from "../../components/swiggy";
import { Modal } from "../../components/ui/dialog";
import { createClient } from "@supabase/supabase-js";
type Row = Record<string, any>;
const roles = ["student", "restaurant", "delivery", "admin"];
const sessionKey = "reverseMenu.session";
const workspaces = [
  {
    title: "Student",
    description: "Share cravings and order food",
    icon: GraduationCap,
  },
  {
    title: "Restaurant partner",
    description: "Publish offers and manage orders",
    icon: ChefHat,
  },
  {
    title: "Delivery partner",
    description: "Pick up and deliver campus orders",
    icon: Bike,
  },
  {
    title: "Platform admin",
    description: "View analytics and manage the demo",
    icon: ShieldCheck,
  },
];
const api = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001";
const pathFor = (r: string) => (r === "student" ? "/" : "/" + r);
const hour = (n: number) => (n % 12 || 12) + ":00 " + (n >= 12 ? "PM" : "AM");
const logo = (
  <span className="logo">
    <b>
      <Utensils size={24} strokeWidth={2.6} />
    </b>
    Reverse<span>Menu</span>
  </span>
);
function Diet({ value }: { value: string }) {
  return <i title={value} className={value === "Veg" ? "veg" : "meat"} />;
}
export default function Page() {
  const path = usePathname(),
    picker = path === "/login",
    login = path.startsWith("/login/"),
    role = path.split("/").pop() || "student",
    student = role === "student";
  const [offline, reportOffline] = useState(false);
  const [register, signup] = useState(false),
    [category, selectCategory] = useState("All"),
    [recommended, recommend] = useState<Row>({}),
    [relevance, searchDemand] = useState("");
  const [offset, rotate] = useState(0);
  const [ready, setReady] = useState(false);
  const [mode, demoMode] = useState(false);
  const [s, set] = useState<Row>(),
    [panel, show] = useState(""),
    [campus, locate] = useState("SECE Campus"),
    [q, query] = useState(""),
    [filter, choose] = useState("All"),
    [toast, tell] = useState(""),
    [form, edit] = useState<Row>({}),
    [busy, wait] = useState(false),
    [now, tick] = useState(0),
    [all, expand] = useState(false);
  const track = useRef<HTMLDivElement>(null),
    last = useRef(""),
    token = useRef("");
  const open = (title: string, data: Row = {}) => {
    edit(data);
    show(title);
  };
  async function call(route: string, data?: Row) {
    const res = await fetch(api + route, {
      method: data ? "POST" : "GET",
      headers: {
        Authorization: token.current,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(data),
    });
    if (res.status === 401 && !login) {
      sessionStorage.removeItem(sessionKey);
      location.replace("/login/" + role);
      throw Error("Sign in again");
    }
    const result = await res.json();
    if (!res.ok)
      throw Error(
        typeof result.detail === "string"
          ? result.detail
          : "Check your entries",
      );
    return result;
  }
  async function refresh() {
    try {
      const state = await call("/state");
      if (state.role !== role) {
        sessionStorage.removeItem(sessionKey);
        location.replace("/login");
        return;
      }
      const summary = JSON.stringify([
        state.notifications.length,
        state.orders.map((o: Row) => o.status),
      ]);
      if (last.current && last.current !== summary)
        tell(
          student
            ? state.orders.at(-1)?.status ||
                state.notifications.at(-1)?.text ||
                "Updated"
            : "Order activity updated",
        );
      last.current = summary;
      reportOffline(false);
      set(state);
    } catch (e: any) {
      reportOffline(true);
      tell(e.message);
    }
  }
  useEffect(() => {
    if (picker) return;
    if (!roles.includes(role)) {
      location.replace("/");
      return;
    }
    if (login) {
      setReady(true);
      call("/demo")
        .then(demoMode)
        .catch(() => tell("API unavailable"));
      return;
    }
    let active = true,
      ws: WebSocket | undefined,
      channel: any;
    const a = JSON.parse(sessionStorage.getItem(sessionKey) || "null");
    if (!a?.token || a.role !== role) {
      location.replace(student ? "/login" : "/login/" + role);
      return;
    }
    async function start() {
      if (!active) return;
      token.current = a.token;
      const params = new URLSearchParams(location.search);
      if (
        student &&
        params.has("state") &&
        (params.has("code") || params.has("error"))
      ) {
        history.replaceState(null, "", "/");
        try {
          if (params.has("error")) throw Error("Swiggy sign-in cancelled.");
          await call("/swiggy/callback", {
            state: params.get("state"),
            code: params.get("code"),
          });
          open("Swiggy discovery");
        } catch (e: any) {
          open("Swiggy discovery", { error: e.message });
        }
      }
      refresh();
      if (a.url) {
        const supa = createClient(a.url, a.anon);
        await supa.realtime.setAuth(a.token);
        channel = supa
          .channel("activity")
          .on(
            "postgres_changes",
            { event: "INSERT", schema: "public", table: "events" },
            refresh,
          )
          .subscribe();
      }
      function connect() {
        if (!active) return;
        ws = new WebSocket(api.replace(/^http/, "ws") + "/ws");
        ws.onopen = () => ws?.send(a.token);
        ws.onmessage = refresh;
        ws.onclose = () => setTimeout(connect, 2000);
      }
      connect();
    }
    start().catch(() => tell("Cannot reach the API. Retrying…"));
    const timer = setInterval(() => tick(Date.now() / 1000), 1000);
    const retry = setInterval(() => {
      if (!token.current) start().catch(() => {});
    }, 5000);
    return () => {
      active = false;
      clearInterval(timer);
      clearInterval(retry);
      ws?.close();
      channel?.unsubscribe();
    };
  }, []);
  useEffect(() => {
    const t = setTimeout(() => tell(""), 3700);
    return () => clearTimeout(t);
  }, [toast]);
  async function act(a: string, data: Row = form, addedFrom?: HTMLElement) {
    if (busy) return;
    wait(true);
    try {
      if (a === "login") {
        if (register) {
          const res = await call("/register", data);
          tell(res.message);
          signup(false);
          return;
        }
        const session = await call("/login/" + role, data);
        sessionStorage.setItem(sessionKey, JSON.stringify(session));
        location.replace(pathFor(role));
        return;
      }
      const result = await call("/action/" + a, data);
      if (addedFrom) flyToCart(addedFrom);
      if (a === "parse") {
        open("Confirm your craving", {
          ...result,
          text: data.text,
          campuses: campus,
        });
        return;
      }
      if (a === "suggest") {
        edit({ ...form, ...result });
        return;
      }
      if (a === "recommend") {
        recommend(result);
        return;
      }
      await refresh();
      tell(result.message);
      if (a === "checkout") {
        open("My orders");
      } else if (
        a === "combo" ||
        (a === "accept" && data.status === "Accepted")
      )
        open("Cart", { point: data.point });
      else if (
        ![
          "read",
          "accept",
          "cart",
          "rate",
          "advance",
          "ready",
          "simulate",
        ].includes(a)
      )
        show("");
    } catch (e: any) {
      tell(e.message);
    } finally {
      wait(false);
    }
  }
  const notice = toast && (
    <div className="toast" role="status">
      {toast}
    </div>
  );
  const field = (
    k: string,
    label: string,
    type = "text",
    options?: string[],
  ) => (
    <label key={k}>
      {label}
      {options ? (
        <select
          value={form[k] || options[0]}
          onChange={(e) => edit({ ...form, [k]: e.target.value })}
        >
          {options.map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
      ) : (
        <input
          required
          type={type}
          value={form[k] ?? ""}
          onChange={(e) => edit({ ...form, [k]: e.target.value })}
        />
      )}
    </label>
  );
  if (picker)
    return (
      <>
        <section className="picker">
          {logo}
          <h2>Choose your role</h2>
          <p>Sign in to your ReverseMenu workspace.</p>
          {workspaces.map(({ title, description, icon: Icon }, index) => (
            <Link
              className="roleOption"
              key={title}
              href={"/login/" + roles[index]}
            >
              <Icon />
              <div>
                <b>{title}</b>
                <p>{description}</p>
              </div>
              <ArrowRight size={18} />
            </Link>
          ))}
        </section>
      </>
    );
  if (login)
    return (
      <>
        {notice}
        <section>
          {logo}
          <h2>{workspaces[roles.indexOf(role)]?.title} login</h2>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              act("login");
            }}
          >
            <fieldset disabled={!ready || busy}>
              {field("email", "Email", "email")}
              {field("password", "Password", "password")}
              <Button disabled={busy}>
                {busy
                  ? "Please wait…"
                  : register
                    ? "Create account"
                    : "Sign in"}
              </Button>
            </fieldset>
          </form>
          {student && (
            <button className="line" onClick={() => signup(!register)}>
              {register ? "Back to sign in" : "Register as a student"}
            </button>
          )}
          {mode && !register && (
            <Button
              variant="outline"
              onClick={() =>
                act("login", {
                  email: role + "@demo.local",
                  password: "Campus123",
                })
              }
            >
              Use demo account
            </Button>
          )}
          {mode && role === "restaurant" && (
            <details>
              <summary>Other demo partners</summary>
              {[
                "The Pizza Project",
                "Burger District",
                "Spice Route",
                "Wok & Roll",
              ].map((name, j) => (
                <button
                  key={name}
                  className="line"
                  onClick={() =>
                    act("login", {
                      email: "restaurant" + (j + 2) + "@demo.local",
                      password: "Campus123",
                    })
                  }
                >
                  {name}
                </button>
              ))}
            </details>
          )}
          <Link className="row mt-5" href="/login">
            <ArrowLeft size={16} /> Choose another role
          </Link>
        </section>
      </>
    );
  if (!s)
    return (
      <main>
        {notice}
        {offline && (
          <button className="outline" onClick={refresh}>
            Retry connection
          </button>
        )}
        <div className="animate-pulse bg-orange-50 h-72 rounded-3xl mt-12" />
        <div className="animate-pulse bg-gray-100 h-64 rounded-3xl mt-8" />
      </main>
    );
  const clusters: Row[] = s.clusters.filter((c: Row) =>
    student
      ? c.campuses === campus && c.status === "Active"
      : role === "restaurant"
        ? s.restaurants.some(
            (x: Row) => s.own.includes(x.id) && x.campuses === c.campuses,
          )
        : true,
  );
  const peak = Math.max(1, ...clusters.map((c) => c.count));
  clusters.sort(
    (a, b) => Number(b.joined) - Number(a.joined) || b.count - a.count,
  );
  if (clusters.length && offset && !all)
    clusters.push(...clusters.splice(0, offset % clusters.length));
  const props = { s, form, call, act, open, campus, refresh };
  const address = s.addresses.find((a: Row) => a.id === s.profile.address);
  const groupCart = s.groupCart.map((g: Row) => ({
    ...s.offers.find((o: Row) => o.id === g.restaurant_offers),
    stage: g.status,
  }));
  const shops: Row[] = s.restaurants.filter((x: Row) => x.campuses === campus);
  const menu = (id: string) => s.items.filter((x: Row) => x.restaurants === id);
  const cart: Row[] = s.cart.map((x: Row) => ({
    ...s.items.find((m: Row) => m.id === x.menu_items),
    qty: x.qty,
    selected: x.options || [],
  }));
  const total = cart.reduce(
    (n, x) =>
      n +
      x.qty *
        (x.price +
          x.selected.reduce(
            (v: number, k: string) => v + (x.options?.[k] || 0),
            0,
          )),
    0,
  );
  const qty = cart.reduce((n, x) => n + x.qty, 0);
  const offers: Row[] = s.offers.filter((o: Row) =>
    student
      ? clusters.some((c) => c.id === o.demand_clusters && c.joined)
      : s.own.includes(o.restaurants),
  );
  const visible = shops.filter(
    (x) =>
      [x.name, ...menu(x.id).map((m: Row) => m.food + " " + (m.cuisine || ""))]
        .join(" ")
        .toLowerCase()
        .includes(q.toLowerCase()) &&
      menu(x.id).some(
        (m: Row) =>
          (category === "All" || m.cuisine === category) &&
          (filter === "All" ||
            (filter === "Under ₹120" ? m.price < 120 : m.diet === filter)),
      ),
  );
  const orders: Row[] = [...s.orders].sort(
    (a, b) =>
      Number(a.status === "Delivered") - Number(b.status === "Delivered") ||
      (b.placed || 0) - (a.placed || 0),
  );
  const cost = Number(form.prep) + Number(form.pack) + Number(form.delivery);
  const item = (m: Row) => {
    const row = cart.find((x) => x.id === m.id);
    const n = row?.qty || 0;
    return (
      <div className="line" key={m.id}>
        <FoodImage item={m} size="thumb" />
        <div className="grow">
          <Diet value={m.diet} /> {m.food}
          <p>
            ₹{m.price} {m.available === false ? "· Sold out" : ""}
          </p>
          {n > 0 && Object.keys(m.options || {}).length > 0 && (
            <details>
              <summary>Customize</summary>
              {Object.entries(m.options).map(([k, v]) => (
                <label key={k} className="option">
                  <input
                    type="checkbox"
                    checked={row?.selected.includes(k)}
                    onChange={(e) =>
                      act("cart", {
                        id: m.id,
                        qty: n,
                        options: e.target.checked
                          ? [...row?.selected, k]
                          : row?.selected.filter((x: string) => x !== k),
                      })
                    }
                  />
                  {k} +₹{String(v)}
                </label>
              ))}
            </details>
          )}
        </div>
        <div className="row">
          {n > 0 && (
            <>
              <button
                aria-label="Remove"
                onClick={() => act("cart", { id: m.id, qty: n - 1 })}
              >
                <Minus />
              </button>
              {n}
            </>
          )}
          <button
            className="outline"
            disabled={m.available === false}
            aria-label={n ? "Add one" : "Add"}
            onClick={(e) =>
              act("cart", { id: m.id, qty: n + 1 }, e.currentTarget)
            }
          >
            {n ? <Plus /> : "Add"}
          </button>
        </div>
      </div>
    );
  };
  const orderList = (
    <>
      {!orders.length && <p>No orders yet.</p>}
      {orders
        .filter(
          (o, j) =>
            student ||
            orders.findIndex((x) =>
              o.delivery_batches
                ? x.delivery_batches === o.delivery_batches &&
                  x.status === o.status
                : o.restaurant_offers
                  ? x.restaurant_offers === o.restaurant_offers &&
                    x.status === o.status
                  : x.id === o.id,
            ) === j,
        )
        .map((o) => (
          <div className="box" key={o.id}>
            <FoodImage item={o} />
            <h3>{o.food}</h3>
            <p>
              {s.restaurants.find((x: Row) => x.id === o.restaurants)?.name} ·{" "}
              {o.campuses} · ₹{o.price}{" "}
              {o.delivery_batches && !student
                ? "· " +
                  orders.filter(
                    (x) => x.delivery_batches === o.delivery_batches,
                  ).length +
                  " orders"
                : ""}
            </p>
            <strong>{o.status}</strong>
            <p>
              {o.point} · {o.eta ? o.eta + " min estimate" : ""}
            </p>
            {role === "delivery" && o.address && (
              <p>
                {[
                  o.address.building,
                  o.address.room,
                  o.address.street,
                  o.address.city,
                  o.address.instructions,
                ].join(", ")}
              </p>
            )}
            {student && (
              <>
                <p>Order #{o.id.slice(-8)}</p>
                {o.restaurant_offers && (
                  <p>
                    Group ·{" "}
                    {
                      s.offers.find((x: Row) => x.id === o.restaurant_offers)
                        ?.confirmed
                    }{" "}
                    confirmed
                  </p>
                )}
                <details open>
                  <summary>Demo receipt & tracking</summary>
                  <p>
                    {o.receipt?.method} · {o.receipt?.status} ·{" "}
                    {o.receipt?.transaction}
                  </p>
                  <p>
                    Food ₹{o.receipt?.subtotal ?? o.price} + fees ₹
                    {o.receipt?.fee || 0}
                  </p>
                  {o.address && (
                    <p>
                      {o.address.building}, {o.address.room} · {o.address.city}
                    </p>
                  )}
                  {o.timeline?.map((t: Row) => (
                    <div className="step" key={t.id}>
                      {t.status} · {new Date(t.at * 1000).toLocaleTimeString()}
                    </div>
                  ))}
                </details>
              </>
            )}
            {student && (
              <>
                {!["Delivered", "Refund simulated"].includes(o.status) && (
                  <div className="row mt-3">
                    <QRCodeSVG value={o.pin} size={80} />
                    <p>
                      Pickup PIN <b>{o.pin}</b>
                    </p>
                  </div>
                )}
                {o.status === "Delivered" && (
                  <div className="row">
                    {o.rating
                      ? "Rated " + o.rating + "/5"
                      : [1, 2, 3, 4, 5].map((r) => (
                          <button
                            key={r}
                            onClick={() => act("rate", { id: o.id, rating: r })}
                          >
                            <Star />
                          </button>
                        ))}
                  </div>
                )}
              </>
            )}
            {role === "restaurant" && o.status === "Preparing" && (
              <button
                className="primary"
                onClick={() => act("ready", { id: o.id })}
              >
                Ready for pickup
              </button>
            )}
            {role === "delivery" && o.status !== "Delivered" && (
              <>
                {o.status === "Arrived at Campus" &&
                  field(o.delivery_batches, "Student PIN")}
                <button
                  className="primary"
                  onClick={() =>
                    act("advance", {
                      id: o.delivery_batches,
                      pin: form[o.delivery_batches] || "",
                    })
                  }
                >
                  {(
                    {
                      Assigned: "Restaurant Pickup",
                      "Restaurant Pickup": "In Transit",
                      "In Transit": "Arrived at Campus",
                    } as Row
                  )[o.status] || "Verify and deliver"}
                </button>
              </>
            )}
          </div>
        ))}
    </>
  );
  const offerList = offers.length > 0 && (
    <section>
      <h2>{student ? "Your group offers" : "Published offers"}</h2>
      <div className="cards">
        {offers.map((o) => (
          <div className="box offer" ref={reveal} key={o.id}>
            <FoodImage item={o} />
            <h3>
              {o.food} · ₹{o.price}
            </h3>
            <p>
              {s.clusters.find((c: Row) => c.id === o.demand_clusters)?.point} ·
              by{" "}
              {hour(
                s.clusters.find((c: Row) => c.id === o.demand_clusters)?.hour,
              )}{" "}
              · {o.status} ·{" "}
              {Math.max(0, Math.ceil(o.expires - (now || Date.now() / 1000)))}s
              left
            </p>
            <progress
              aria-label="Group confirmations"
              max={o.minimum}
              value={o.confirmed}
            />
            <p key={o.confirmed} className="milestone">
              {o.confirmed}/{o.minimum} confirmed
            </p>
            <p>
              {s.restaurants.find((x: Row) => x.id === o.restaurants)?.name} · ★{" "}
              {s.restaurants
                .find((x: Row) => x.id === o.restaurants)
                ?.rating?.toFixed(1) || "—"}
            </p>
            <p>
              {o.prepTime || 20} min prep + {o.travel || 10} min travel ·
              capacity {o.capacity || o.minimum}
            </p>
            {(o.dishes || []).map((id: string) => (
              <p key={id}>{s.items.find((x: Row) => x.id === id)?.food}</p>
            ))}
            {o.status === "Cancelled" && (
              <p>Offer closed. Any payment was reversed in demo mode.</p>
            )}
            {!!o.simulated && <p>{o.simulated} simulated buyers</p>}
            {student && o.available && (
              <>
                <button
                  className="line"
                  onClick={() => act("recommend", { id: o.demand_clusters })}
                >
                  {s.ai ? "AI recommendation" : "Compare bids"}
                </button>
                {recommended.id === o.id && <p>{recommended.reason}</p>}
                <button
                  className="line"
                  onClick={() =>
                    act("accept", { id: o.id, status: "Interested" })
                  }
                >
                  I'm interested
                </button>
                <button
                  className="primary"
                  onClick={(e) =>
                    act(
                      "accept",
                      { id: o.id, status: "Accepted" },
                      e.currentTarget,
                    )
                  }
                >
                  Accept & add to cart
                </button>
              </>
            )}
            {!student && o.status === "Open" && (
              <>
                {!o.confirmed && (
                  <button
                    className="outline"
                    onClick={() =>
                      open("Publish offer", {
                        ...s.clusters.find(
                          (x: Row) => x.id === o.demand_clusters,
                        ),
                        ...o,
                        id: o.demand_clusters,
                        offerId: o.id,
                        prep: o.costs[0],
                        pack: o.costs[1],
                        delivery: o.costs[2],
                        minutes: 15,
                      })
                    }
                  >
                    Edit offer
                  </button>
                )}
                <button
                  className="line"
                  onClick={() => act("expire", { id: o.id })}
                >
                  Expire offer
                </button>
              </>
            )}
          </div>
        ))}
      </div>
    </section>
  );
  const scroll = (id: string) =>
    document.getElementById(id)?.scrollIntoView({
      behavior: document.documentElement.classList.contains("still")
        ? "instant"
        : "smooth",
    });
  const search = (
    <label className="search">
      <Search size={20} />
      <input
        placeholder="Search dishes or restaurants"
        value={q}
        onChange={(e) => {
          query(e.target.value);
          if (e.target.value) scroll("restaurants");
        }}
      />
    </label>
  );
  return (
    <>
      {notice}
      <header>
        <nav>
          {logo}
          {student ? (
            <>
              <button
                className="location"
                onClick={() => open("Select campus")}
              >
                <MapPin size={19} />
                {campus}
                <ChevronDown size={16} />
              </button>
              {search}
              <div className="navlinks">
                <button onClick={() => scroll("demand")}>
                  <Radio />
                  Live Demand
                </button>
                <button onClick={() => open("My orders")}>
                  <ClipboardList />
                  Orders
                </button>
                <button data-cart onClick={() => open("Cart")}>
                  <ShoppingBag />
                  Cart {qty + groupCart.length || ""}
                </button>
              </div>
            </>
          ) : (
            <h3 className="capitalize">{role} workspace</h3>
          )}
          <button
            className="profile"
            aria-label="Account"
            onClick={() => open("Account")}
          >
            <UserRound size={21} />
          </button>
        </nav>
      </header>
      <main>
        {offline && (
          <button className="outline" onClick={refresh}>
            Connection lost · Retry
          </button>
        )}
        {student ? (
          <>
            <div className="mobile">{search}</div>
            <div className="marketBar">
              <button onClick={() => open("Addresses", { manage: true })}>
                <MapPin size={16} />
                {address && address.campuses === campus
                  ? address.building + " · " + address.room
                  : "Set delivery location"}
              </button>
              <button onClick={() => open("Notifications")}>
                <Bell size={17} /> Notifications ·{" "}
                {s.notifications.filter((x: Row) => !x.read).length}
              </button>
            </div>
            <div className="hero" {...tilt}>
              <Meal />
              <div>
                <div className="eyebrow">
                  <Sparkles size={16} fill="currentColor" /> CAMPUS GROUP
                  ORDERING
                </div>
                <h1>
                  Your craving, <em>your menu.</em>
                </h1>
                <p>
                  Tell us what you want to eat. Team up with campus
                  <br className="desktop" /> foodies and unlock exclusive group
                  deals.
                </p>
                <button
                  className="primary"
                  onClick={() => open("Create My Menu")}
                >
                  <Plus size={21} /> Create My Menu <ArrowRight size={19} />
                </button>
              </div>
            </div>
            {s.history.filter((x: Row) => !x.cancelled && x.campuses === campus)
              .length > 0 && (
              <div className="chips">
                <b>Based on your requests</b>
                {s.history
                  .filter((x: Row) => !x.cancelled && x.campuses === campus)
                  .slice(-3)
                  .map((x: Row) => (
                    <button
                      key={x.id}
                      onClick={() => open("Confirm your craving", x)}
                    >
                      <FoodImage item={x} size="thumb" />
                      {x.food} · ₹{x.budget}
                    </button>
                  ))}
              </div>
            )}
            {offerList}
            <section id="demand">
              <div className="heading">
                <h2>
                  Live Campus Demand{" "}
                  <small>
                    <b /> LIVE
                  </small>
                </h2>
                <div className="row">
                  <button className="view" onClick={() => expand(!all)}>
                    {all ? "Show less" : "View all"}
                  </button>
                  {!all &&
                    clusters.length > 1 &&
                    [-1, 1].map((n) => (
                      <button
                        className="circle"
                        key={n}
                        aria-label={n === 1 ? "Next" : "Previous"}
                        onClick={() => {
                          const el = track.current!;
                          if (el.scrollWidth <= el.clientWidth) {
                            rotate(
                              (offset + n + clusters.length) % clusters.length,
                            );
                            return;
                          }
                          el.scrollBy({
                            left: n * 300,
                            behavior:
                              document.documentElement.classList.contains(
                                "still",
                              )
                                ? "instant"
                                : "smooth",
                          });
                        }}
                      >
                        {n === 1 ? <ArrowRight /> : <ArrowLeft />}
                      </button>
                    ))}
                </div>
              </div>
              <div ref={track} className={all ? "cards" : "rail"}>
                {clusters.map((c) => (
                  <article key={c.id} ref={reveal} {...tilt}>
                    <div className="photo">
                      <FoodImage item={c} size="cover" />
                      <span>
                        <Users size={16} fill="currentColor" />
                        {c.count} students
                      </span>
                    </div>
                    <div className="info">
                      <h3>
                        <Diet value={c.diet} />
                        {c.food}
                      </h3>
                      <p>
                        Under ₹{c.budget} <b>·</b> <Clock3 size={15} /> By{" "}
                        {hour(c.hour).replace(
                          ":00",
                          ":" + String(c.minute || 0).padStart(2, "0"),
                        )}
                      </p>
                      <progress
                        aria-label="Students relative to the largest campus group"
                        max={peak}
                        value={c.count}
                      />
                      <ClusterDetails c={c} />
                      {c.joined && (
                        <div className="line">
                          <button
                            onClick={() =>
                              open("Confirm your craving", {
                                ...c.mine,
                                replace: c.id,
                              })
                            }
                          >
                            Edit
                          </button>
                          <button onClick={() => act("leave", { id: c.id })}>
                            Leave
                          </button>
                        </div>
                      )}
                      {all && (
                        <p>
                          {c.diet} · {c.campuses}
                        </p>
                      )}
                      <button
                        className="outline"
                        disabled={c.joined}
                        onClick={() => act("join", { id: c.id })}
                      >
                        {c.joined ? (
                          <>
                            <Check /> Joined
                          </>
                        ) : (
                          <>
                            <Plus /> Join demand
                          </>
                        )}
                      </button>
                    </div>
                  </article>
                ))}
                {!clusters.length && <p>Start the first craving on campus.</p>}
              </div>
            </section>
            <section id="restaurants">
              <Button
                variant="outline"
                onClick={() => open("Swiggy discovery")}
              >
                {s.liveDiscovery
                  ? "Browse Swiggy Food · Live"
                  : "Explore Swiggy · Simulated"}
              </Button>
              <div className="heading">
                <h2>
                  {s.demo ? "Demo campus restaurants" : "Campus restaurants"}
                </h2>
                <button
                  className="filter"
                  onClick={() => open("Filter restaurants")}
                >
                  <SlidersHorizontal size={17} />
                  {filter === "All" ? "Filters" : filter}
                </button>
              </div>
              <div className="chips">
                {[
                  "All",
                  ...new Set<string>(
                    s.items.map((m: Row) => m.cuisine).filter(Boolean),
                  ),
                ].map((k) => (
                  <button
                    aria-pressed={category === k}
                    key={k}
                    onClick={() => selectCategory(k)}
                  >
                    {k}
                  </button>
                ))}
              </div>
              <div className="cards">
                {visible.map((x) => (
                  <button
                    key={x.id}
                    className="shop"
                    ref={reveal}
                    {...tilt}
                    onClick={() => open(x.name, x)}
                  >
                    <FoodImage item={x} size="wide" />
                    <h3>{x.name}</h3>
                    <div className="row">
                      <Star size={17} fill="green" color="green" />
                      {x.rating.toFixed(1)} · {x.minutes}–{x.minutes + 5} mins
                    </div>
                    <p>
                      {menu(x.id)
                        .map((x: Row) => x.food)
                        .join(", ")}
                    </p>
                  </button>
                ))}
                {!visible.length && (
                  <p>No matches. Try another campus or filter.</p>
                )}
              </div>
            </section>
          </>
        ) : (
          <>
            <h1 className="capitalize">{role} dashboard</h1>
            <p>
              {s.demo
                ? "Demo campus · Simulated buyers " +
                  (s.simulatedBuyers ? "enabled for new offers" : "off")
                : "Live marketplace"}
            </p>
            {role === "admin" ? (
              <>
                <section className="cards">
                  {Object.entries(s.stats).map(([k, v]) => (
                    <div className="box" key={k}>
                      {k}
                      <h2>{String(v)}</h2>
                    </div>
                  ))}
                </section>
                <p>
                  GOV is the value of confirmed orders. Contribution uses
                  partner-entered group costs. All payments are simulated.
                </p>
                <p className="bubble">{s.insights}</p>
                <h2>Demand funnel</h2>
                <ResponsiveContainer height={220}>
                  <BarChart
                    data={["Requests", "Offers", "Orders"].map((name) => ({
                      name,
                      count: s.stats[name],
                    }))}
                  >
                    <XAxis dataKey="name" />
                    <YAxis />
                    <Tooltip />
                    <Bar dataKey="count" fill="#FC8019" />
                  </BarChart>
                </ResponsiveContainer>
                <h2>Campus comparison</h2>
                {s.campuses.map((x: Row) => (
                  <div className="line" key={x.id}>
                    {x.id} ·{" "}
                    {clusters
                      .filter((c) => c.campuses === x.id)
                      .reduce((n, c) => n + c.count, 0)}{" "}
                    requests
                  </div>
                ))}
                {s.demo && (
                  <div className="row flex-wrap">
                    <button
                      className="outline"
                      onClick={() => act("simulate", { enabled: true })}
                    >
                      Enable simulated buyers
                    </button>
                    <button
                      className="outline"
                      onClick={() => act("simulate", { enabled: false })}
                    >
                      Disable simulated buyers
                    </button>
                    <button
                      className="primary"
                      onClick={() => {
                        if (confirm("Restore the seeded demo?")) act("reset");
                      }}
                    >
                      Reset Demo
                    </button>
                  </div>
                )}
              </>
            ) : role === "delivery" ? (
              <section>
                <h2>Assigned batches</h2>
                {orderList}
              </section>
            ) : (
              <>
                <section>
                  <h2>Demand opportunities</h2>
                  <div className="bubble">{s.insights}</div>
                  <input
                    className="filter"
                    placeholder="Filter dish or diet"
                    value={relevance}
                    onChange={(e) => searchDemand(e.target.value)}
                  />
                  {!clusters.length && <p>No demand yet.</p>}
                  <div className="cards">
                    {clusters
                      .filter(
                        (c) =>
                          c.status === "Active" &&
                          (c.food + " " + c.diet)
                            .toLowerCase()
                            .includes(relevance.toLowerCase()),
                      )
                      .map((c) => (
                        <div className="box" key={c.id}>
                          <FoodImage item={c} />
                          <h3>{c.food}</h3>
                          <p>
                            {c.campuses} · {c.diet} · {hour(c.hour)}
                          </p>
                          <p>
                            {c.count} students · ₹{c.budget} each
                          </p>
                          <ClusterDetails c={c} />
                          <b>Potential GOV ₹{c.count * c.budget}</b>
                          <button
                            className="primary"
                            onClick={() =>
                              open("Publish offer", {
                                ...c,
                                food: c.food + (c.id === "0" ? " + Gravy" : ""),
                                price: c.budget - 1,
                                minimum: Math.min(20, c.count),
                                minutes: 15,
                                capacity: c.count,
                                prepTime: 20,
                                travel: 10,
                                margin: 10,
                                dishes: [],
                                prep: 40,
                                delivery: 15,
                                pack: 8,
                              })
                            }
                          >
                            Build offer
                          </button>
                        </div>
                      ))}
                  </div>
                </section>
                {offerList}
                <section>
                  <h2>Kitchen queue</h2>
                  <p>
                    Booked revenue ₹
                    {orders.reduce(
                      (n, x) =>
                        n +
                        (["Waiting", "Refund simulated"].includes(x.status)
                          ? 0
                          : x.price),
                      0,
                    )}{" "}
                    · {orders.length} orders
                  </p>
                  {orderList}
                </section>
                <section>
                  <h2>Menu management</h2>
                  {s.items
                    .filter((x: Row) => s.own.includes(x.restaurants))
                    .map((x: Row) => (
                      <button
                        className="line"
                        key={x.id}
                        onClick={() =>
                          open("Menu item", {
                            ...x,
                            available: x.available === false ? "No" : "Yes",
                          })
                        }
                      >
                        <FoodImage item={x} size="thumb" />
                        {x.food} · ₹{x.price} · Edit
                      </button>
                    ))}
                  <button
                    className="outline"
                    onClick={() => open("Menu item", { diet: "Veg" })}
                  >
                    Add item
                  </button>
                </section>
              </>
            )}
          </>
        )}
      </main>
      {panel && (
        <Modal title={panel} close={() => show("")}>
          {panel === "Checkout" || panel === "Addresses" ? (
            <Checkout {...props} />
          ) : panel === "Confirm your craving" ? (
            <Concierge {...props} />
          ) : panel === "Notifications" ? (
            <>
              {!s.notifications.length && <p>No notifications yet.</p>}
              {!!s.notifications.length && (
                <button className="outline" onClick={() => act("read", {})}>
                  Mark all read
                </button>
              )}
              {[...s.notifications]
                .sort((a, b) => (b.at || 0) - (a.at || 0))
                .map((n) => (
                  <button
                    key={n.id}
                    className="line text-left"
                    disabled={n.read}
                    onClick={() => act("read", { id: n.id })}
                  >
                    {!n.read && <strong>●</strong>}
                    {n.text}
                  </button>
                ))}
            </>
          ) : panel === "Swiggy discovery" ? (
            <Swiggy call={call} initial={form.error} />
          ) : panel === "Account" ? (
            <>
              <p>{s.profile.email || role + " workspace"}</p>
              {student && (
                <button
                  className="line"
                  onClick={() => open("Addresses", { manage: true })}
                >
                  Manage addresses
                </button>
              )}
              {student && (
                <details>
                  <summary>My demand history</summary>
                  {s.history.map((x: Row) => (
                    <p key={x.id}>
                      <FoodImage item={x} size="thumb" />
                      {x.food} · ₹{x.budget} ·{" "}
                      {x.cancelled
                        ? "Left"
                        : s.clusters.find((c: Row) => c.id === x.cluster)
                            ?.status || "Submitted"}
                    </p>
                  ))}
                  {!s.history.length && <p>No requests yet.</p>}
                </details>
              )}
              <a
                href="/photos/credits.html"
                target="_blank"
                rel="noopener noreferrer"
                className="line"
              >
                Photo credits & licences <ArrowRight size={16} />
              </a>
              <p>Switch workspace</p>
              {roles.map((r) => (
                <a className="line capitalize" key={r} href={"/login/" + r}>
                  {r} login <ArrowRight />
                </a>
              ))}
              <button
                className="outline"
                onClick={async () => {
                  sessionStorage.removeItem(sessionKey);
                  await call("/logout", {}).catch(() => {});
                  location.replace("/login");
                }}
              >
                Sign out
              </button>
            </>
          ) : panel === "Select campus" ? (
            s.campuses.map((x: Row) => (
              <button
                className="line"
                key={x.id}
                onClick={() => {
                  locate(x.id);
                  show("");
                }}
              >
                {x.id}
                {campus === x.id && <Check />}
              </button>
            ))
          ) : panel === "Filter restaurants" ? (
            ["All", "Veg", "Non-veg", "Under ₹120"].map((x) => (
              <button
                key={x}
                className="line"
                onClick={() => {
                  choose(x);
                  show("");
                }}
              >
                {x}
                {filter === x && <Check />}
              </button>
            ))
          ) : panel === "My orders" ? (
            orderList
          ) : panel === "Cart" ? (
            <>
              {groupCart.map((o: Row) => (
                <div className="box" key={o.id}>
                  <FoodImage item={o} />
                  <strong>Group deal · {o.stage}</strong>
                  <h3>
                    {o.food} · ₹{o.price}
                  </h3>
                  {o.available ? (
                    o.stage === "Accepted" ? (
                      <button
                        className="primary"
                        onClick={() => open("Checkout", { id: o.id })}
                      >
                        Review group order
                      </button>
                    ) : (
                      <button
                        className="primary"
                        onClick={() =>
                          act("accept", { id: o.id, status: "Accepted" })
                        }
                      >
                        Accept offer
                      </button>
                    )
                  ) : (
                    <p>Unavailable · compare other offers</p>
                  )}
                  <button
                    className="line"
                    onClick={() =>
                      act("accept", { id: o.id, status: "Remove" })
                    }
                  >
                    Remove
                  </button>
                </div>
              ))}
              {cart.length ? (
                <>
                  {cart.map(item)}
                  <button
                    className="primary"
                    onClick={() => open("Checkout", { point: form.point })}
                  >
                    Checkout · ₹{total} before fees
                  </button>
                </>
              ) : (
                <p>No regular dishes yet.</p>
              )}
              <button
                className="line"
                onClick={() => {
                  show("");
                  scroll("restaurants");
                }}
              >
                Continue shopping
              </button>
            </>
          ) : form.name ? (
            <>
              <p>
                {form.campuses} · {form.minutes} min estimate · Pickup free or
                ₹15 delivery
              </p>
              {menu(form.id).map(item)}
              {!!total && (
                <button className="primary" onClick={() => open("Cart")}>
                  View cart · ₹{total}
                </button>
              )}
            </>
          ) : panel === "Create My Menu" ? (
            <>
              <Assistant />
              <p>
                {s.ai ? "Gemini" : "Local parser"} · {campus} · Describe the
                meal, portions, restrictions and deadline.
              </p>
              <textarea
                placeholder="I want chicken rice with gravy under ₹100 before 7 PM."
                onChange={(e) => edit({ text: e.target.value })}
              />
              <button
                disabled={busy || !form.text}
                className="primary"
                onClick={() => act("parse")}
              >
                {busy ? "Reading…" : "Review craving"} <ArrowRight />
              </button>
            </>
          ) : (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                act(
                  panel === "Publish offer"
                    ? "publish"
                    : panel === "Menu item"
                      ? "menu"
                      : "request",
                );
              }}
            >
              {field("food", "Dish")}
              {panel !== "Publish offer" &&
                field("diet", "Diet", "text", ["Veg", "Non-veg"])}
              {field("price", "Price (₹)", "number")}
              {["Menu item", "Publish offer"].includes(panel) && (
                <>
                  <label>
                    Dish photo URL (optional)
                    <input
                      type="url"
                      pattern="https://.*"
                      placeholder="https://…/dish.jpg"
                      value={form.photoUrl || ""}
                      onChange={(e) =>
                        edit({ ...form, photoUrl: e.target.value })
                      }
                    />
                  </label>
                  <p>
                    Use a public HTTPS photo you have permission to share for
                    this dish. Leave blank for a representative image.
                  </p>
                  <label>
                    Key ingredients (optional)
                    <input
                      maxLength={180}
                      placeholder="e.g. chicken, rice"
                      value={form.ingredients || ""}
                      onChange={(e) =>
                        edit({ ...form, ingredients: e.target.value })
                      }
                    />
                  </label>
                </>
              )}
              {panel === "Menu item" && (
                <>
                  <label>
                    Cuisine
                    <input
                      value={form.cuisine || ""}
                      onChange={(e) =>
                        edit({ ...form, cuisine: e.target.value })
                      }
                    />
                  </label>
                  <label>
                    Variants & add-ons
                    <input
                      placeholder="Large=25,Soda=20"
                      value={form.extras || ""}
                      onChange={(e) =>
                        edit({ ...form, extras: e.target.value })
                      }
                    />
                  </label>
                  {field("available", "Available", "text", ["Yes", "No"])}
                </>
              )}
              {panel === "Publish offer" && (
                <>
                  <p>
                    {form.count} students · Due {hour(form.hour)}
                  </p>
                  <div className="grid grid-cols-2 gap-x-3">
                    {field("capacity", "Meal capacity", "number")}
                    {field("margin", "Minimum margin %", "number")}
                    {field("prepTime", "Prep minutes", "number")}
                    {field("travel", "Transit minutes", "number")}
                    {field("minimum", "Minimum orders", "number")}
                    {field("minutes", "Expires in minutes", "number")}
                    {field("prep", "Prep & food ₹", "number")}
                    {field("pack", "Packaging ₹", "number")}
                    {field("delivery", "Platform & delivery ₹", "number")}
                  </div>
                  <p>Select dishes · {form.point}</p>
                  {s.items
                    .filter(
                      (m: Row) =>
                        s.own.includes(m.restaurants) && m.available !== false,
                    )
                    .map((m: Row) => (
                      <label key={m.id} className="option">
                        <input
                          type="checkbox"
                          checked={(form.dishes || []).includes(m.id)}
                          onChange={(e) =>
                            edit({
                              ...form,
                              dishes: e.target.checked
                                ? [...(form.dishes || []), m.id]
                                : form.dishes.filter((x: string) => x !== m.id),
                            })
                          }
                        />
                        {m.food} ₹{m.price}
                      </label>
                    ))}
                  <button
                    type="button"
                    className="outline"
                    disabled={busy}
                    onClick={() => act("suggest", form)}
                  >
                    {s.ai ? "Get Gemini proposal" : "Suggest sustainable price"}
                  </button>
                  {form.reason && <p className="bubble">{form.reason}</p>}
                  <p>
                    Potential GOV ₹{form.count * form.price} · Contribution ₹
                    {form.price - cost}/order (
                    {Math.round((100 * (form.price - cost)) / form.price)}%)
                  </p>
                </>
              )}
              <button disabled={busy} className="primary">
                {panel === "Publish offer"
                  ? "Publish offer"
                  : panel === "Menu item"
                    ? "Save item"
                    : "Confirm & match"}
              </button>
            </form>
          )}
        </Modal>
      )}
    </>
  );
}
