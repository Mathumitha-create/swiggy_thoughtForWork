"use client";
import { useLayoutEffect, useRef, useState } from "react";
import { Welcome } from "./experience";
import { usePathname } from "next/navigation";

import { Pause, Play, Volume2, VolumeX } from "lucide-react";

export function CampusIntro({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  if (path !== "/login" && !path.startsWith("/login/")) return children;
  return (
    <main className="login">
      <LoginVisual />
      {children}
    </main>
  );
}

function LoginVisual() {
  const panel = useRef<HTMLDivElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const [src, setSrc] = useState("");
  const [muted, mute] = useState(true);
  const [paused, setPaused] = useState(true);

  useLayoutEffect(() => {
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    function selectFilm() {
      const box = panel.current!;
      setSrc(
        motion.matches
          ? ""
          : box.clientWidth < box.clientHeight * 0.95
            ? "/videos/campus-intro-portrait.mp4"
            : "/videos/campus-intro.mp4",
      );
    }
    selectFilm();
    motion.addEventListener("change", selectFilm);
    return () => motion.removeEventListener("change", selectFilm);
  }, []);

  function togglePlayback() {
    const player = video.current!;
    if (player.paused) player.play().catch(() => setPaused(true));
    else player.pause();
  }

  return (
    <div className="loginVisual" ref={panel}>
      {!src ? (
        <Welcome />
      ) : (
        <div
          role="group"
          aria-label="ReverseMenu campus introduction"
          className="intro"
        >
          <video
            ref={video}
            src={src}
            loop
            autoPlay
            muted={muted}
            playsInline
            aria-label="Students combine their biryani requests with AI and enjoy a ₹99 group meal. Your craving. Your budget. Your campus."
            onError={() => setSrc("")}
            onPlaying={() => setPaused(false)}
            onPause={() => setPaused(true)}
          />
          <div className="filmControls">
            <button
              onClick={() => mute(!muted)}
              aria-label={muted ? "Enable sound" : "Mute sound"}
            >
              {muted ? <VolumeX size={19} /> : <Volume2 size={19} />}
            </button>
            <button
              onClick={togglePlayback}
              aria-label={paused ? "Resume video" : "Pause video"}
            >
              {paused ? <Play size={18} /> : <Pause size={18} />}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
