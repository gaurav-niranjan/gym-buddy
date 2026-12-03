"use client";

import { useEffect, useRef } from "react";

const SPECKS = 28;
const COLORS = ["#d4ff3a", "#bef264"];

/** Floating, twinkling lime specks on a fixed canvas behind the page. */
export default function Specks() {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;

    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const rand = (a: number, b: number) => a + Math.random() * (b - a);
    let W = 0;
    let H = 0;
    let frame = 0;

    const resize = () => {
      const dpr = window.devicePixelRatio || 1;
      W = innerWidth;
      H = innerHeight;
      canvas.width = W * dpr;
      canvas.height = H * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();
    addEventListener("resize", resize);

    const specks = Array.from({ length: SPECKS }, () => ({
      x: rand(0, W), y: rand(0, H), r: rand(1.4, 3.6),
      vx: rand(-0.3, 0.3), vy: rand(-0.3, 0.3),
      color: COLORS[Math.floor(Math.random() * COLORS.length)],
      alpha: rand(0.3, 0.8), phase: rand(0, Math.PI * 2),
    }));

    const draw = (t: number) => {
      ctx.clearRect(0, 0, W, H);
      for (const s of specks) {
        if (!still) {
          s.x += s.vx;
          s.y += s.vy;
          // Wrap around the screen edges.
          if (s.x < -20) s.x = W + 20; else if (s.x > W + 20) s.x = -20;
          if (s.y < -20) s.y = H + 20; else if (s.y > H + 20) s.y = -20;
        }
        ctx.globalAlpha = s.alpha * (0.55 + 0.45 * Math.sin(t / 900 + s.phase * 3)); // twinkle
        ctx.fillStyle = ctx.shadowColor = s.color;
        ctx.shadowBlur = s.r * 6;
        ctx.beginPath();
        ctx.arc(s.x, s.y, s.r, 0, Math.PI * 2);
        ctx.fill();
      }
      if (!still) frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);

    return () => {
      cancelAnimationFrame(frame);
      removeEventListener("resize", resize);
    };
  }, []);

  return <canvas id="bg-canvas" ref={ref} aria-hidden="true" />;
}
