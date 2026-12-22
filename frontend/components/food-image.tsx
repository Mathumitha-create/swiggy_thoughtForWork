"use client";
import { useState } from "react";

type Source = { url: string; source: string };
type ImageInfo = {
  url?: string | null;
  source?: string;
  fallback?: string | null;
  title?: string;
  sources?: Source[];
  parts?: ImageInfo[];
};
type Food = { image?: ImageInfo; name?: string; food?: string; diet?: string };
const failed = new Map<string, number>();
const api = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001";
const labels: Record<string, string> = {
  Restaurant: "Restaurant photo",
  Swiggy: "Swiggy listing",
  Representative: "Representative image",
};

export function FoodImage({
  item,
  size = "card",
}: {
  item: Food;
  size?: "card" | "thumb" | "wide" | "cover";
}) {
  const [, retry] = useState(0);
  const meta = item.image || {};
  const title = meta.title || item.food || item.name || "Menu";
  const sources = meta.sources ?? [
    { url: meta.url, source: meta.source },
    { url: meta.fallback, source: "Representative" },
  ];
  const active = sources.find(
    ({ url }) => url && (failed.get(url) || 0) < Date.now(),
  );
  const url = active?.url;
  const source = active?.source || "Representative";
  const label = labels[source] || source;
  if (!url && meta.parts?.length)
    return (
      <span className="mealPhotos">
        {meta.parts.map((part, index) => (
          <FoodImage key={index} item={{ image: part }} size={size} />
        ))}
      </span>
    );
  // Never substitute an unrelated photo or a decorative placeholder.
  if (!url)
    return (
      <span
        className={"foodVisual fv-" + size + " unavailablePhoto"}
        aria-label={"No verified photo for " + title}
      >
        {title}
      </span>
    );
  const src = url.startsWith("/media/") ? api + url : url;
  return (
    <span className={"foodVisual fv-" + size} title={label + " · " + title}>
      <img
        key={src}
        src={src}
        alt={title + " · " + label}
        width={384}
        height={256}
        loading="lazy"
        decoding="async"
        referrerPolicy="no-referrer"
        onError={() => {
          if (failed.size >= 512) failed.delete(failed.keys().next().value!);
          failed.set(url, Date.now() + 300000);
          retry((n) => n + 1);
        }}
      />
      <small>
        {size === "thumb" && source === "Representative"
          ? "Illustrative"
          : source}
      </small>
    </span>
  );
}
