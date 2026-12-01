import { useEffect, useRef } from 'react';

interface Dot {
  x: number;
  y: number;
  vx: number;
  vy: number;
  r: number;
  color: string;
  twinkle: number;
}

const COLORS = ['165,180,252', '129,140,248', '103,232,249', '255,255,255', '232,200,114'];

/**
 * A lightweight canvas constellation: drifting dots, links between near neighbours and a soft
 * pull toward the pointer. No dependencies. Pauses while the tab is hidden and draws a single
 * still frame for users who prefer reduced motion.
 */
export function Particles({
  density = 0.00007,
  maxDots = 120,
  linkDistance = 130,
  className = '',
  opacity = 1,
}: {
  density?: number;
  maxDots?: number;
  linkDistance?: number;
  className?: string;
  opacity?: number;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext('2d');
    if (!canvas || !ctx) return;

    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    let width = 0;
    let height = 0;
    let dots: Dot[] = [];
    let raf = 0;
    let last = performance.now();
    const pointer = { x: -9999, y: -9999, active: false };

    function seed() {
      const count = Math.min(maxDots, Math.max(26, Math.round(width * height * density)));
      dots = Array.from({ length: count }, () => ({
        x: Math.random() * width,
        y: Math.random() * height,
        vx: (Math.random() - 0.5) * 0.28,
        vy: (Math.random() - 0.5) * 0.28,
        r: Math.random() * 1.5 + 0.5,
        color: COLORS[Math.floor(Math.random() * COLORS.length)],
        twinkle: Math.random() * Math.PI * 2,
      }));
    }

    function resize() {
      const parent = canvas!.parentElement;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = parent?.clientWidth ?? window.innerWidth;
      height = parent?.clientHeight ?? window.innerHeight;
      canvas!.width = Math.round(width * dpr);
      canvas!.height = Math.round(height * dpr);
      canvas!.style.width = `${width}px`;
      canvas!.style.height = `${height}px`;
      ctx!.setTransform(dpr, 0, 0, dpr, 0, 0);
      seed();
      if (reduceMotion) draw(0);
    }

    function draw(dt: number) {
      ctx!.clearRect(0, 0, width, height);
      const t = performance.now() / 1000;

      for (const d of dots) {
        if (!reduceMotion) {
          // Gentle pull toward the pointer.
          if (pointer.active) {
            const dx = pointer.x - d.x;
            const dy = pointer.y - d.y;
            const dist = Math.hypot(dx, dy);
            if (dist < 190 && dist > 1) {
              d.vx += (dx / dist) * 0.0035 * dt;
              d.vy += (dy / dist) * 0.0035 * dt;
            }
          }
          d.vx *= 0.995;
          d.vy *= 0.995;
          d.x += d.vx * dt * 0.06;
          d.y += d.vy * dt * 0.06;
          if (d.x < -10) d.x = width + 10;
          if (d.x > width + 10) d.x = -10;
          if (d.y < -10) d.y = height + 10;
          if (d.y > height + 10) d.y = -10;
        }
        const glow = 0.45 + 0.4 * Math.sin(t * 1.4 + d.twinkle);
        ctx!.beginPath();
        ctx!.fillStyle = `rgba(${d.color},${glow})`;
        ctx!.arc(d.x, d.y, d.r, 0, Math.PI * 2);
        ctx!.fill();
      }

      // Links between near neighbours (and to the pointer).
      for (let i = 0; i < dots.length; i++) {
        const a = dots[i];
        for (let j = i + 1; j < dots.length; j++) {
          const b = dots[j];
          const dist = Math.hypot(a.x - b.x, a.y - b.y);
          if (dist < linkDistance) {
            ctx!.strokeStyle = `rgba(129,140,248,${(1 - dist / linkDistance) * 0.28})`;
            ctx!.lineWidth = 0.7;
            ctx!.beginPath();
            ctx!.moveTo(a.x, a.y);
            ctx!.lineTo(b.x, b.y);
            ctx!.stroke();
          }
        }
        if (pointer.active) {
          const dist = Math.hypot(a.x - pointer.x, a.y - pointer.y);
          if (dist < 160) {
            ctx!.strokeStyle = `rgba(103,232,249,${(1 - dist / 160) * 0.45})`;
            ctx!.lineWidth = 0.9;
            ctx!.beginPath();
            ctx!.moveTo(a.x, a.y);
            ctx!.lineTo(pointer.x, pointer.y);
            ctx!.stroke();
          }
        }
      }
    }

    function frame(now: number) {
      const dt = Math.min(now - last, 50);
      last = now;
      draw(dt);
      raf = requestAnimationFrame(frame);
    }

    function start() {
      if (reduceMotion || raf) return;
      last = performance.now();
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
    function onPointerMove(e: PointerEvent) {
      const rect = canvas!.getBoundingClientRect();
      pointer.x = e.clientX - rect.left;
      pointer.y = e.clientY - rect.top;
      pointer.active = pointer.x >= 0 && pointer.y >= 0 && pointer.x <= rect.width && pointer.y <= rect.height;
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
  }, [density, maxDots, linkDistance]);

  return <canvas ref={canvasRef} aria-hidden className={`absolute inset-0 ${className}`} style={{ opacity }} />;
}
