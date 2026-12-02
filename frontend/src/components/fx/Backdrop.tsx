import { Particles } from './Particles';

/** A soft glow made from a radial gradient, so it needs no blur filter (blur is very costly to paint). */
function Glow({ className, rgb, alpha }: { className: string; rgb: string; alpha: number }) {
  return (
    <div
      className={`absolute rounded-full will-change-transform ${className}`}
      style={{ background: `radial-gradient(closest-side, rgba(${rgb},${alpha}), rgba(${rgb},0))` }}
    />
  );
}

/**
 * Fixed full-screen atmosphere behind the UI: aurora glows, a faint grid and a particle
 * constellation. `hero` is the bolder version used on the sign-in screens. The whole thing sits
 * on its own compositor layer, so the page content above it never forces it to repaint.
 */
export function Backdrop({ variant = 'subtle' }: { variant?: 'hero' | 'subtle' }) {
  const hero = variant === 'hero';
  return (
    <div
      aria-hidden
      className="pointer-events-none fixed inset-0 z-0 overflow-hidden bg-ink-950"
      style={{ transform: 'translateZ(0)', contain: 'strict' }}
    >
      <Glow className="-left-[15%] -top-[25%] h-[75vmax] w-[75vmax] animate-drift-a" rgb="79,70,229" alpha={hero ? 0.5 : 0.2} />
      <Glow className="-bottom-[30%] -right-[15%] h-[70vmax] w-[70vmax] animate-drift-b" rgb="124,58,237" alpha={hero ? 0.42 : 0.16} />
      <Glow className="left-[30%] top-[25%] h-[45vmax] w-[45vmax]" rgb="34,211,238" alpha={hero ? 0.16 : 0.06} />
      <div
        className="bg-grid absolute inset-0 opacity-50"
        style={{ maskImage: 'radial-gradient(ellipse 70% 60% at 50% 40%, #000 20%, transparent 75%)' }}
      />
      <Particles
        opacity={hero ? 1 : 0.5}
        fps={hero ? 40 : 30}
        density={hero ? 0.00006 : 0.00003}
        maxDots={hero ? 95 : 55}
      />
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_center,transparent_40%,rgba(5,7,15,0.85)_100%)]" />
    </div>
  );
}
