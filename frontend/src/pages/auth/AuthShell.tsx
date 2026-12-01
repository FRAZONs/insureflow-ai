import type { ReactNode } from 'react';
import { motion } from 'framer-motion';
import { Backdrop } from '../../components/fx/Backdrop';
import { EASE, Stagger, StaggerItem } from '../../components/fx/motion';
import { Icon, Logo, type IconName } from '../../components/ui/Icon';

const FEATURES: { icon: IconName; title: string; text: string }[] = [
  { icon: 'bolt', title: 'Instant, transparent quotes', text: 'See exactly how your premium is built, factor by factor.' },
  { icon: 'policies', title: 'Cover that activates in seconds', text: 'Pay once and your policy goes live the moment it clears.' },
  { icon: 'eye', title: 'Claims you can actually follow', text: 'Every status change, timestamped and visible to you.' },
];

export function AuthShell({ title, subtitle, children }: { title: string; subtitle?: string; children: ReactNode }) {
  return (
    <div className="relative min-h-screen overflow-hidden">
      <Backdrop variant="hero" />

      <div className="relative z-10 mx-auto grid min-h-screen max-w-6xl items-center gap-14 px-5 py-10 lg:grid-cols-[1.1fr_1fr] lg:px-8">
        {/* Brand story (desktop) */}
        <section className="hidden lg:block">
          <motion.div initial={{ opacity: 0, y: -10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6, ease: EASE }}>
            <Logo size={42} />
          </motion.div>

          <motion.h1
            initial={{ opacity: 0, y: 24, filter: 'blur(8px)' }}
            animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
            transition={{ duration: 0.8, ease: EASE, delay: 0.1 }}
            className="mt-12 font-display text-6xl font-semibold leading-[1.05] tracking-tight text-fg"
          >
            Insurance,
            <br />
            <span className="gradient-text">beautifully</span> <span className="gradient-text-gold">simple.</span>
          </motion.h1>

          <motion.p
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.7, ease: EASE, delay: 0.25 }}
            className="mt-5 max-w-md text-lg text-fg-muted"
          >
            Quotes, policies, payments and claims in one calm, connected place.
          </motion.p>

          <Stagger className="mt-10 max-w-md space-y-3">
            {FEATURES.map((f) => (
              <StaggerItem key={f.title}>
                <div className="flex items-start gap-4 rounded-2xl border border-white/[0.07] bg-white/[0.035] p-4 backdrop-blur-md transition duration-300 hover:border-white/15 hover:bg-white/[0.06]">
                  <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-indigo-500/30 to-violet-500/20 text-accent ring-1 ring-inset ring-indigo-400/30">
                    <Icon name={f.icon} />
                  </span>
                  <div>
                    <p className="font-medium text-fg">{f.title}</p>
                    <p className="mt-0.5 text-sm text-fg-muted">{f.text}</p>
                  </div>
                </div>
              </StaggerItem>
            ))}
          </Stagger>

          <div className="mt-10 flex items-center gap-3 text-xs text-fg-faint">
            <span className="relative flex h-2 w-2">
              <span className="absolute inline-flex h-full w-full animate-ping-soft rounded-full bg-emerald-400" />
              <span className="relative inline-flex h-2 w-2 rounded-full bg-emerald-400" />
            </span>
            All systems operational · Demonstration platform, pricing and payments are simulated
          </div>
        </section>

        {/* Form card */}
        <motion.div
          initial={{ opacity: 0, y: 30, scale: 0.97 }}
          animate={{ opacity: 1, y: 0, scale: 1 }}
          transition={{ duration: 0.7, ease: EASE, delay: 0.1 }}
          className="mx-auto w-full max-w-md"
        >
          <div className="mb-7 flex justify-center lg:hidden">
            <Logo size={40} />
          </div>
          <div className="relative">
            <div className="absolute -inset-px rounded-[1.6rem] bg-gradient-to-br from-indigo-400/50 via-white/10 to-violet-500/40 opacity-70 blur-[1px]" />
            <div className="glass relative rounded-3xl p-7 sm:p-9">
              <h2 className="font-display text-3xl font-semibold tracking-tight text-fg">{title}</h2>
              {subtitle && <p className="mt-1.5 mb-6 text-sm text-fg-muted">{subtitle}</p>}
              {!subtitle && <div className="mb-6" />}
              {children}
            </div>
          </div>
          <p className="mt-6 text-center text-xs text-fg-faint lg:hidden">
            Demonstration platform. Pricing and payments are simulated.
          </p>
        </motion.div>
      </div>
    </div>
  );
}
