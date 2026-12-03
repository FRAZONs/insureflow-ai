import { useRef, type ButtonHTMLAttributes, type MouseEvent, type ReactNode } from 'react';
import { motion } from 'framer-motion';
import { EASE } from '../fx/motion';

type Variant = 'primary' | 'secondary' | 'danger' | 'ghost';

const VARIANTS: Record<Variant, string> = {
  primary: 'btn-primary',
  secondary: 'btn-secondary',
  danger: 'btn-danger',
  ghost: 'btn-ghost',
};

export function Button({
  variant = 'primary',
  loading = false,
  className = '',
  children,
  disabled,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; loading?: boolean }) {
  return (
    <button type="button" {...rest} disabled={disabled || loading} className={`btn ${VARIANTS[variant]} ${className}`}>
      {loading && (
        <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-white/30 border-t-white" aria-hidden />
      )}
      {loading ? 'Please wait…' : children}
    </button>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
  eyebrow,
}: {
  title: string;
  subtitle?: ReactNode;
  actions?: ReactNode;
  eyebrow?: string;
}) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.5, ease: EASE }}
      className="mb-7 flex flex-wrap items-end justify-between gap-4"
    >
      <div>
        {eyebrow && <p className="mb-2 text-xs font-medium uppercase tracking-[0.18em] text-accent-strong">{eyebrow}</p>}
        <h1 className="font-display text-3xl font-semibold leading-tight tracking-tight text-fg sm:text-4xl">{title}</h1>
        {subtitle && <p className="mt-2 max-w-2xl text-sm text-fg-muted sm:text-base">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </motion.div>
  );
}

/** Glass panel with a soft spotlight that follows the cursor. */
export function Card({
  title,
  children,
  className = '',
  lift = false,
}: {
  title?: ReactNode;
  children: ReactNode;
  className?: string;
  lift?: boolean;
}) {
  const frame = useRef(0);
  function onMove(e: MouseEvent<HTMLElement>) {
    const el = e.currentTarget;
    const { clientX, clientY } = e;
    if (frame.current) return; // at most one style write per animation frame
    frame.current = requestAnimationFrame(() => {
      frame.current = 0;
      const rect = el.getBoundingClientRect();
      el.style.setProperty('--mx', `${clientX - rect.left}px`);
      el.style.setProperty('--my', `${clientY - rect.top}px`);
    });
  }
  return (
    <section onMouseMove={onMove} className={`card ${lift ? 'card-lift' : ''} ${className}`}>
      <div className="relative">
        {title && <h2 className="mb-4 font-display text-lg font-semibold tracking-tight text-fg">{title}</h2>}
        {children}
      </div>
    </section>
  );
}

type Tone = 'green' | 'blue' | 'amber' | 'slate' | 'red' | 'violet';

const TONES: Record<Tone, string> = {
  green: 'bg-emerald-400/10 text-emerald-300 ring-emerald-400/25',
  blue: 'bg-sky-400/10 text-sky-300 ring-sky-400/25',
  amber: 'bg-amber-400/10 text-amber-300 ring-amber-400/25',
  slate: 'bg-white/[0.06] text-fg-muted ring-white/10',
  red: 'bg-rose-400/10 text-rose-300 ring-rose-400/25',
  violet: 'bg-violet-400/10 text-violet-300 ring-violet-400/25',
};

const DOTS: Record<Tone, string> = {
  green: 'bg-emerald-400',
  blue: 'bg-sky-400',
  amber: 'bg-amber-400',
  slate: 'bg-fg-faint',
  red: 'bg-rose-400',
  violet: 'bg-violet-400',
};

const STATUS_TONE: Record<string, Tone> = {
  ACCEPT: 'green',
  VERIFY: 'green',
  REJECT: 'red',
  INSUFFICIENT_EVIDENCE: 'amber',
  ACTIVE: 'green',
  VERIFIED: 'green',
  SUCCEEDED: 'green',
  APPROVED: 'green',
  SETTLED: 'green',
  ELIGIBLE: 'green',
  CONVERTED: 'green',
  ACCEPTED: 'blue',
  OPEN: 'blue',
  SUBMITTED: 'blue',
  PENDING: 'amber',
  PENDING_PAYMENT: 'amber',
  PENDING_REVIEW: 'amber',
  UNDER_REVIEW: 'amber',
  REFER: 'amber',
  NOT_STARTED: 'slate',
  REJECTED: 'red',
  DECLINE: 'red',
  FAILED: 'red',
  CANCELLED: 'slate',
  EXPIRED: 'slate',
  WITHDRAWN: 'slate',
  REFUNDED: 'violet',
  PARTIALLY_REFUNDED: 'violet',
};

export function StatusBadge({ status }: { status: string | null | undefined }) {
  if (!status) return null;
  const tone = STATUS_TONE[status] ?? 'slate';
  const live = tone === 'amber';
  return (
    <span className={`inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset ${TONES[tone]}`}>
      <span className="relative flex h-1.5 w-1.5">
        {live && <span className={`absolute inline-flex h-full w-full animate-ping-soft rounded-full ${DOTS[tone]}`} />}
        <span className={`relative inline-flex h-1.5 w-1.5 rounded-full ${DOTS[tone]}`} />
      </span>
      {status.replace(/_/g, ' ')}
    </span>
  );
}

/** Label + control + optional error, wired for accessibility. */
export function Field({
  id,
  label,
  error,
  hint,
  children,
}: {
  id: string;
  label: string;
  error?: string;
  hint?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div>
      <label htmlFor={id} className="label">
        {label}
      </label>
      {children}
      {hint && !error && <p className="mt-1.5 text-xs text-fg-muted">{hint}</p>}
      {error && (
        <p id={`${id}-error`} role="alert" className="mt-1.5 text-xs text-rose-300">
          {error}
        </p>
      )}
    </div>
  );
}

export function Pager({ page, pages, onChange }: { page: number; pages: number; onChange: (p: number) => void }) {
  if (pages <= 1) return null;
  return (
    <nav aria-label="Pagination" className="mt-4 flex items-center justify-end gap-3 text-sm">
      <Button variant="secondary" className="btn-sm" disabled={page <= 1} onClick={() => onChange(page - 1)}>
        Previous
      </Button>
      <span className="text-fg-muted">
        Page {page} of {pages}
      </span>
      <Button variant="secondary" className="btn-sm" disabled={page >= pages} onClick={() => onChange(page + 1)}>
        Next
      </Button>
    </nav>
  );
}

export function Notice({ tone = 'info', children }: { tone?: 'info' | 'success' | 'warning'; children: ReactNode }) {
  const tones = {
    info: 'border-sky-400/25 bg-sky-400/[0.07] text-sky-100 before:bg-sky-400',
    success: 'border-emerald-400/25 bg-emerald-400/[0.07] text-emerald-100 before:bg-emerald-400',
    warning: 'border-amber-400/25 bg-amber-400/[0.07] text-amber-100 before:bg-amber-400',
  };
  return (
    <div
      className={`relative overflow-hidden rounded-xl border p-3.5 pl-5 text-sm before:absolute before:inset-y-0 before:left-0 before:w-1 ${tones[tone]}`}
    >
      {children}
    </div>
  );
}

/** A horizontally scrollable wrapper so tables never break the mobile layout. */
export function TableWrap({ children }: { children: ReactNode }) {
  return <div className="-mx-5 overflow-x-auto px-5">{children}</div>;
}

export function DescriptionList({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-1 gap-x-8 gap-y-1 text-sm sm:grid-cols-2">
      {items.map(([k, v]) => (
        <div key={k} className="flex justify-between gap-3 border-b border-white/[0.06] py-2 sm:block">
          <dt className="text-xs uppercase tracking-wider text-fg-muted">{k}</dt>
          <dd className="text-right font-medium text-fg sm:mt-0.5 sm:text-left">{v ?? '—'}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Shimmering placeholder block. */
export function Skeleton({ className = 'h-4 w-full' }: { className?: string }) {
  return <div className={`skeleton ${className}`} />;
}
