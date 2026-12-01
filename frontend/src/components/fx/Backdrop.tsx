import { Particles } from './Particles';

/**
 * Fixed full-screen atmosphere behind the UI: aurora glows, a faint perspective grid and the
 * particle constellation. `hero` is the bold version used on the sign-in screens.
 */
export function Backdrop({ variant = 'subtle' }: { variant?: 'hero' | 'subtle' }) {
  const hero = variant === 'hero';
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 z-0 overflow-hidden bg-ink-950">
      <div
        className={`absolute -left-[12%] -top-[18%] h-[60vmax] w-[60vmax] animate-drift-a rounded-full bg-indigo-600 blur-[120px] ${hero ? 'opacity-40' : 'opacity-[0.18]'}`}
      />
      <div
        className={`absolute -bottom-[25%] -right-[10%] h-[55vmax] w-[55vmax] animate-drift-b rounded-full bg-violet-600 blur-[130px] ${hero ? 'opacity-35' : 'opacity-[0.14]'}`}
      />
      <div
        className={`absolute left-[35%] top-[30%] h-[34vmax] w-[34vmax] animate-drift-a rounded-full bg-cyan-500 blur-[140px] ${hero ? 'opacity-[0.18]' : 'opacity-[0.07]'}`}
      />
      <div
        className="bg-grid absolute inset-0 opacity-60"
        style={{ maskImage: 'radial-gradient(ellipse 70% 60% at 50% 40%, #000 20%, transparent 75%)' }}
      />
      <Particles opacity={hero ? 1 : 0.55} density={hero ? 0.00009 : 0.00005} />
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_center,transparent_40%,rgba(5,7,15,0.85)_100%)]" />
    </div>
  );
}
