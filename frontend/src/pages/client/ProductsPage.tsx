import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { motion } from 'framer-motion';
import { productsApi } from '../../api/endpoints';
import type { Product, ProductLine } from '../../api/types';
import { Stagger, StaggerItem } from '../../components/fx/motion';
import { PageHeader } from '../../components/ui';
import { Icon, type IconName } from '../../components/ui/Icon';
import { QueryState } from '../../components/ui/QueryState';
import { formatMoney } from '../../lib/money';

const LINES: ProductLine[] = ['LIFE', 'HEALTH', 'MOTOR', 'TRAVEL'];

const LINE_STYLE: Record<ProductLine, { icon: IconName; accent: string; label: string }> = {
  LIFE: { icon: 'policies', accent: 'from-violet-400 to-fuchsia-400', label: 'Life' },
  HEALTH: { icon: 'sparkle', accent: 'from-emerald-300 to-teal-400', label: 'Health' },
  MOTOR: { icon: 'bolt', accent: 'from-amber-300 to-orange-400', label: 'Motor' },
  TRAVEL: { icon: 'arrow', accent: 'from-sky-300 to-cyan-400', label: 'Travel' },
};

export function ProductsPage() {
  const [line, setLine] = useState<ProductLine | ''>('');
  const products = useQuery({ queryKey: ['products', line], queryFn: () => productsApi.list(line || undefined) });

  return (
    <div>
      <PageHeader
        eyebrow="Plans"
        title="Find the cover that fits"
        subtitle="Browse our plans and get an instant (simulated) quote."
      />
      <div role="tablist" aria-label="Product line" className="mb-8 flex flex-wrap gap-2">
        {(['', ...LINES] as const).map((l) => {
          const active = line === l;
          return (
            <button
              key={l || 'ALL'}
              role="tab"
              type="button"
              aria-selected={active}
              onClick={() => setLine(l)}
              className={`relative rounded-full px-4 py-1.5 text-sm font-medium transition-colors ${
                active ? 'text-white' : 'text-fg-muted hover:text-fg'
              }`}
            >
              {active && (
                <motion.span
                  layoutId="product-line-pill"
                  className="absolute inset-0 rounded-full bg-gradient-to-r from-indigo-500 to-violet-500 shadow-glow"
                  transition={{ type: 'spring', stiffness: 400, damping: 32 }}
                />
              )}
              {!active && <span className="absolute inset-0 rounded-full border border-white/10 bg-white/[0.04]" />}
              <span className="relative">{l ? LINE_STYLE[l].label : 'All'}</span>
            </button>
          );
        })}
      </div>
      <QueryState query={products} isEmpty={(d) => d.items.length === 0} empty="No products available.">
        {(d) => (
          <div className="space-y-10">
            {LINES.filter((l) => d.items.some((p) => p.line === l)).map((l) => (
              <section key={`${l}-${line}`}>
                <h2 className="mb-4 flex items-center gap-3 font-display text-2xl font-semibold tracking-tight text-fg">
                  <span className={`grid h-9 w-9 place-items-center rounded-xl bg-gradient-to-br ${LINE_STYLE[l].accent} text-ink-950`}>
                    <Icon name={LINE_STYLE[l].icon} className="h-5 w-5" />
                  </span>
                  {LINE_STYLE[l].label}
                </h2>
                <Stagger className="grid gap-5 md:grid-cols-2">
                  {d.items
                    .filter((p) => p.line === l)
                    .map((p) => (
                      <StaggerItem key={p.id} className="h-full">
                        <ProductCard product={p} />
                      </StaggerItem>
                    ))}
                </Stagger>
              </section>
            ))}
          </div>
        )}
      </QueryState>
    </div>
  );
}

function ProductCard({ product: p }: { product: Product }) {
  const accent = LINE_STYLE[p.line as ProductLine]?.accent ?? 'from-indigo-400 to-violet-400';
  return (
    <article className="card card-lift group flex h-full flex-col">
      <span className={`absolute inset-x-0 top-0 h-px bg-gradient-to-r ${accent} opacity-70`} />
      <div className="relative flex items-start justify-between gap-3">
        <h3 className="font-display text-xl font-semibold tracking-tight text-fg">{p.name}</h3>
        <span className="shrink-0 rounded-full border border-white/10 bg-white/[0.05] px-2.5 py-0.5 font-mono text-[11px] text-fg-muted">
          {p.code}
        </span>
      </div>
      <p className="relative mt-2 text-sm leading-relaxed text-fg-muted">{p.description}</p>

      <dl className="relative mt-4 grid grid-cols-3 gap-3 rounded-xl border border-white/[0.06] bg-black/20 p-3 text-xs">
        <div className="col-span-3 sm:col-span-1">
          <dt className="uppercase tracking-wider text-fg-faint">Cover</dt>
          <dd className="mt-0.5 font-medium text-fg">
            {formatMoney(p.min_sum_insured).replace(/\.00$/, '')} – {formatMoney(p.max_sum_insured).replace(/\.00$/, '')}
          </dd>
        </div>
        <div>
          <dt className="uppercase tracking-wider text-fg-faint">Terms</dt>
          <dd className="mt-0.5 font-medium text-fg">{p.term_options_years.join(', ')} yr</dd>
        </div>
        <div>
          <dt className="uppercase tracking-wider text-fg-faint">Entry age</dt>
          <dd className="mt-0.5 font-medium text-fg">
            {p.min_entry_age}–{p.max_entry_age}
          </dd>
        </div>
      </dl>

      <div className="relative mt-4 grid flex-1 gap-4 text-sm sm:grid-cols-2">
        <div>
          <h4 className="mb-1.5 text-xs font-medium uppercase tracking-wider text-emerald-300">Included</h4>
          <ul className="space-y-1.5">
            {p.features.map((f) => (
              <li key={f} className="flex gap-2 text-fg-soft">
                <Icon name="check" className="mt-0.5 h-4 w-4 shrink-0 text-emerald-300" />
                <span>{f}</span>
              </li>
            ))}
          </ul>
        </div>
        <div>
          <h4 className="mb-1.5 text-xs font-medium uppercase tracking-wider text-rose-300">Not covered</h4>
          <ul className="space-y-1.5">
            {p.exclusions.map((f) => (
              <li key={f} className="flex gap-2 text-fg-muted">
                <Icon name="close" className="mt-0.5 h-4 w-4 shrink-0 text-rose-300/80" />
                <span>{f}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>

      <div className="relative mt-6">
        <Link to={`/quotes?product=${encodeURIComponent(p.code)}`} className="btn btn-primary w-full sm:w-auto">
          Get a quote
          <Icon name="arrow" className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
        </Link>
      </div>
    </article>
  );
}
