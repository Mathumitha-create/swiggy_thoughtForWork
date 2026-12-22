"use client";
import { useEffect, useRef, type PointerEvent } from "react";
import { inView } from "framer-motion";
import { Bot, Users } from "lucide-react";

function limited() {
  return (
    matchMedia("(prefers-reduced-motion: reduce)").matches ||
    navigator.hardwareConcurrency <= 4 ||
    ((navigator as Navigator & { deviceMemory?: number }).deviceMemory ?? 8) <=
      4
  );
}
export function MotionSettings() {
  useEffect(() => {
    const media = matchMedia("(prefers-reduced-motion: reduce)");
    const sync = () =>
      document.documentElement.classList.toggle("still", limited());
    sync();
    media.addEventListener("change", sync);
    return () => media.removeEventListener("change", sync);
  }, []);
  return null;
}

function follow(e: PointerEvent<HTMLElement>) {
  if (e.pointerType !== "mouse" || limited()) return;
  const el = e.currentTarget,
    r = el.getBoundingClientRect();
  el.style.setProperty("--x", String((e.clientX - r.left) / r.width - 0.5));
  el.style.setProperty("--y", String((e.clientY - r.top) / r.height - 0.5));
}
function reset(e: PointerEvent<HTMLElement>) {
  for (const k of ["--x", "--y"]) e.currentTarget.style.removeProperty(k);
}
export const tilt = { onPointerMove: follow, onPointerLeave: reset };
export function reveal(el: HTMLElement | null) {
  if (!el || limited()) return;
  return inView(
    el,
    () => {
      el.classList.add("arrived");
    },
    { amount: 0.06 },
  );
}
export function Meal() {
  const scene = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const node = scene.current!;
    return inView(node, () => {
      node.classList.add("playing");
      return () => node.classList.remove("playing");
    });
  }, []);
  return (
    <span className="scene" aria-hidden="true" ref={scene}>
      <span className="platter">
        <img src="/scene/bowl.webp" alt="" fetchPriority="high" />
      </span>
      {[
        "leaf",
        "chilli",
        "tomato",
        "fries",
        "spice",
        "leaf",
        "tomato",
        "leaf",
        "spice",
      ].map((food, i) => (
        <span key={i} className={"garnish g" + i}>
          <img alt="" src={"/scene/" + food + ".webp"} />
        </span>
      ))}
    </span>
  );
}
export function Welcome() {
  return (
    <div className="welcome" {...tilt}>
      <div>
        <h1>
          Your craving,
          <br />
          <em>your menu.</em>
        </h1>
        <p>Team up with campus foodies for group deals.</p>
      </div>
      <Meal />
    </div>
  );
}
export function Assistant() {
  return (
    <div className="assistant">
      <Bot aria-hidden /> <span>Similar requests form a group</span>
      <span className="merge" aria-hidden>
        <b />
        <b />
        <b />
        <Users size={19} />
      </span>
    </div>
  );
}

export function flyToCart(button: HTMLElement) {
  const food = button.closest(".line,.box")?.querySelector("img");
  const target = document.querySelector("[data-cart]");
  if (!food || !target || limited()) return;
  const from = food.getBoundingClientRect(),
    to = target.getBoundingClientRect();
  const x = from.left + from.width / 2 - 22,
    y = from.top + from.height / 2 - 22;
  const dx = to.left + to.width / 2 - 22 - x,
    dy = to.top + to.height / 2 - 22 - y;
  const copy = food.cloneNode() as HTMLImageElement;
  copy.alt = "";
  copy.className = "flying";
  copy.style.left = x + "px";
  copy.style.top = y + "px";
  document.body.append(copy);
  const flight = copy.animate(
    [
      { transform: "scale(1)" },
      {
        transform:
          "translate(" +
          dx * 0.45 +
          "px," +
          (dy * 0.45 - 65) +
          "px) scale(1.2)",
      },
      {
        transform: "translate(" + dx + "px," + dy + "px) scale(.25)",
        opacity: 0,
      },
    ],
    { duration: 610, easing: "ease-in-out" },
  );
  flight.onfinish = flight.oncancel = () => copy.remove();
}
