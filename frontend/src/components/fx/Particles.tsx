import { useEffect, useRef } from 'react';

interface Dot {
  x: number;
  y: number;
  vx: number;
  vy: number;
  r: number;
  phase: number;
}

// Dots are grouped by colour so the fill style is set a handful of times per frame, not per dot.
const COLORS = ['#a5b4fc', '#818cf8', '#67e8f9', '#ffffff', '#e8c872'];
const LINK_ALPHAS = [0.1, 0.2, 0.32];

/**
 * A lightweight canvas constellation: drifting dots, links between near neighbours and a soft
 * pull toward the pointer. Built to be cheap: links are batched into three strokes per frame,
 * the frame rate is capped, the pixel ratio is 1 and the dot count scales down on weaker devices.
 * It pauses while the tab is hidden and draws one still frame for users who prefer reduced motion.
 */
export function Particles({
  density = 0.00004,
  maxDots = 80,
  linkDistance = 115,
  fps = 30,
  className = '',
  opacity = 1,
}: {
  density?: number;
  maxDots?: number;
  linkDistance?: number;
  fps?: number;
  className?: string;
  opacity?: number;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext('2d', { alpha: true });
    if (!canvas || !ctx) return;

    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const weak = (navigator.hardwareConcurrency ?? 8) <= 4 || ((navigator as { deviceMemory?: number }).deviceMemory ?? 8) <= 4;
    const scale = weak ? 0.55 : 1;
    const frameMs = 1000 / fps;
    let width = 0;
    let height = 0;
    let dots: Dot[][] = COLORS.map(() => []);
    let all: Dot[] = [];
    let raf = 0;
    let lastFrame = 0;
    const pointer = { x: -9999, y: -9999, active: false };
    const linkSq = linkDistance * linkDistance;

    function seed() {
      const count = Math.min(Math.round(maxDots * scale), Math.max(18, Math.round(width * height * density * scale)));
      dots = COLORS.map(() => []);
      all = [];
      for (let i = 0; i < count; i++) {
        const d: Dot = {
          x: Math.random() * width,
          y: Math.random() * height,
          vx: (Math.random() - 0.5) * 0.3,
          vy: (Math.random() - 0.5) * 0.3,
          r: Math.random() * 1.4 + 0.6,
          phase: Math.random() * Math.PI * 2,
        };
        dots[i % COLORS.length].push(d);
        all.push(d);
      }
    }

    function resize() {
      const parent = canvas!.parentElement;
      width = parent?.clientWidth ?? window.innerWidth;
      height = parent?.clientHeight ?? window.innerHeight;
      canvas!.width = width; // pixel ratio 1: this is a soft decorative layer
      canvas!.height = height;
      canvas!.style.width = `${width}px`;
      canvas!.style.height = `${height}px`;
      seed();
      draw(16, performance.now());
    }

    function draw(dt: number, now: number) {
      ctx!.clearRect(0, 0, width, height);
      const t = now / 1000;

      // Move.
      if (!reduceMotion) {
        for (const d of all) {
          if (pointer.active) {
            const dx = pointer.x - d.x;
            const dy = pointer.y - d.y;
            const distSq = dx * dx + dy * dy;
            if (distSq < 36100 && distSq > 1) {
              const dist = Math.sqrt(distSq);
              d.vx += (dx / dist) * 0.0035 * dt;
              d.vy += (dy / dist) * 0.0035 * dt;
            }
          }
          d.vx *= 0.995;
          d.vy *= 0.995;
          d.x += d.vx * dt * 0.06;
          d.y += d.vy * dt * 0.06;
          if (d.x < -10) d.x = width + 10;
          else if (d.x > width + 10) d.x = -10;
          if (d.y < -10) d.y = height + 10;
          else if (d.y > height + 10) d.y = -10;
        }
      }

      // Links: three alpha buckets, one stroke each.
      const buckets: number[][] = [[], [], []];
      for (let i = 0; i < all.length; i++) {
        const a = all[i];
        for (let j = i + 1; j < all.length; j++) {
          const b = all[j];
          const dx = a.x - b.x;
          const dy = a.y - b.y;
          const distSq = dx * dx + dy * dy;
          if (distSq < linkSq) {
            const k = distSq < linkSq * 0.25 ? 2 : distSq < linkSq * 0.6 ? 1 : 0;
            buckets[k].push(a.x, a.y, b.x, b.y);
          }
        }
      }
      ctx!.lineWidth = 0.8;
      ctx!.strokeStyle = '#818cf8';
      for (let k = 0; k < 3; k++) {
        const seg = buckets[k];
        if (!seg.length) continue;
        ctx!.globalAlpha = LINK_ALPHAS[k];
        ctx!.beginPath();
        for (let s = 0; s < seg.length; s += 4) {
          ctx!.moveTo(seg[s], seg[s + 1]);
          ctx!.lineTo(seg[s + 2], seg[s + 3]);
        }
        ctx!.stroke();
      }

      // Lines from the pointer to nearby dots (one stroke).
      if (pointer.active) {
        ctx!.globalAlpha = 0.35;
        ctx!.strokeStyle = '#67e8f9';
        ctx!.beginPath();
        for (const d of all) {
          const dx = d.x - pointer.x;
          const dy = d.y - pointer.y;
          if (dx * dx + dy * dy < 22500) {
            ctx!.moveTo(d.x, d.y);
            ctx!.lineTo(pointer.x, pointer.y);
          }
        }
        ctx!.stroke();
      }

      // Dots, grouped by colour.
      for (let c = 0; c < COLORS.length; c++) {
        ctx!.fillStyle = COLORS[c];
        for (const d of dots[c]) {
          ctx!.globalAlpha = 0.45 + 0.4 * Math.sin(t * 1.4 + d.phase);
          ctx!.beginPath();
          ctx!.arc(d.x, d.y, d.r, 0, Math.PI * 2);
          ctx!.fill();
        }
      }
      ctx!.globalAlpha = 1;
    }

    function frame(now: number) {
      raf = requestAnimationFrame(frame);
      const elapsed = now - lastFrame;
      if (elapsed < frameMs) return; // frame-rate cap
      lastFrame = now;
      draw(Math.min(elapsed, 50), now);
    }

    function start() {
      if (reduceMotion || raf) return;
      lastFrame = performance.now();
      raf = requestAnimationFrame(frame);
    }
    function stop() {
      cancelAnimationFrame(raf);
      raf = 0;
    }
    function onVisibility() {
      if (document.hidden) stop();
      else start();
    }
    let moveQueued = false;
    function onPointerMove(e: PointerEvent) {
      if (moveQueued) return;
      moveQueued = true;
      requestAnimationFrame(() => {
        moveQueued = false;
        const rect = canvas!.getBoundingClientRect();
        pointer.x = e.clientX - rect.left;
        pointer.y = e.clientY - rect.top;
        pointer.active = pointer.x >= 0 && pointer.y >= 0 && pointer.x <= rect.width && pointer.y <= rect.height;
      });
    }
    function onPointerLeave() {
      pointer.active = false;
    }

    resize();
    start();
    const observer = new ResizeObserver(resize);
    if (canvas.parentElement) observer.observe(canvas.parentElement);
    window.addEventListener('pointermove', onPointerMove, { passive: true });
    document.documentElement.addEventListener('pointerleave', onPointerLeave);
    document.addEventListener('visibilitychange', onVisibility);

    return () => {
      stop();
      observer.disconnect();
      window.removeEventListener('pointermove', onPointerMove);
      document.documentElement.removeEventListener('pointerleave', onPointerLeave);
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, [density, maxDots, linkDistance, fps]);

  return <canvas ref={canvasRef} aria-hidden className={`absolute inset-0 ${className}`} style={{ opacity }} />;
}
