import { Link } from 'react-router-dom';
import type { Card } from '../../api/agent';
import { AnimatedNumber } from '../../components/fx/motion';
import { StatusBadge } from '../../components/ui';
import { Icon } from '../../components/ui/Icon';
import { formatDate } from '../../lib/dates';
import { formatMoney } from '../../lib/money';

const shell = 'rounded-2xl border border-white/10 bg-black/25 p-4';

function Row({ children }: { children: React.ReactNode }) {
  return <li className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2.5">{children}</li>;
}

/** Renders one structured card. Cards come from the agent harness (built from tool results). */
export function CardView({ card }: { card: Card }) {
  switch (card.type) {
    case 'products':
      return (
        <div className="grid gap-3 sm:grid-cols-2">
          {card.items.map((p) => (
            <div key={p.code} className={`${shell} flex flex-col`}>
              <div className="flex items-start justify-between gap-2">
                <p className="font-display text-base font-semibold text-fg">{p.name}</p>
                <span className="shrink-0 rounded-full border border-white/10 bg-white/[0.05] px-2 py-0.5 text-[10px] uppercase tracking-wider text-fg-muted">
                  {p.line}
                </span>
              </div>
              {p.description && <p className="mt-1 line-clamp-2 text-xs text-fg-muted">{p.description}</p>}
              <p className="mt-2 text-xs text-fg-soft">
                Cover {formatMoney(p.min_sum_insured).replace(/\.00$/, '')} – {formatMoney(p.max_sum_insured).replace(/\.00$/, '')}
              </p>
              <p className="text-xs text-fg-muted">Terms: {p.term_options_years.join(', ')} yr</p>
              <Link
                to={`/quotes?product=${encodeURIComponent(p.code)}`}
                className="mt-3 inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
              >
                Get a quote <Icon name="arrow" className="h-3.5 w-3.5" />
              </Link>
            </div>
          ))}
        </div>
      );

    case 'quote': {
      const q = card.quote;
      return (
        <div className={`${shell} relative overflow-hidden`}>
          <span className="absolute inset-x-0 top-0 h-px bg-gradient-to-r from-indigo-400 via-violet-400 to-cyan-300" />
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="text-xs uppercase tracking-wider text-fg-muted">
                {q.product_code.replace(/_/g, ' ')} · {formatMoney(q.sum_insured).replace(/\.00$/, '')} cover · {q.term_years} yr
              </p>
              <p className="mt-1 font-display text-4xl font-semibold tracking-tight">
                <span className="gradient-text-gold">
                  <AnimatedNumber value={q.premium.amount} money />
                </span>
              </p>
              <p className="text-xs text-fg-muted">Estimated premium · valid until {formatDate(q.valid_until)}</p>
            </div>
            <StatusBadge status={q.decision} />
          </div>
          {q.decision_reasons && q.decision_reasons.length > 0 && (
            <p className="mt-2 text-xs text-fg-muted">
              Reasons: {q.decision_reasons.map((r) => r.replace(/_/g, ' ').toLowerCase()).join('; ')}
            </p>
          )}
          {q.breakdown && q.breakdown.length > 0 && (
            <details className="group mt-3">
              <summary className="cursor-pointer text-xs font-medium text-accent hover:underline">How this was calculated</summary>
              <ul className="mt-2 divide-y divide-white/[0.06] text-xs">
                {q.breakdown.map((b, i) => (
                  <Row key={i}>
                    <span className="max-w-[60%] text-fg-soft">{b.label}</span>
                    <span className="text-fg-muted">
                      {b.value} {b.effect ? `→ ${b.effect}` : ''}
                    </span>
                  </Row>
                ))}
              </ul>
            </details>
          )}
        </div>
      );
    }

    case 'comparison': {
      const lowest = Math.min(...card.options.map((o) => o.premium.amount));
      return (
        <div className={`${shell} overflow-x-auto`}>
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Plan</th>
                <th scope="col">Premium</th>
                <th scope="col">Decision</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.06]">
              {card.options.map((o) => (
                <tr key={o.product_code}>
                  <td className="text-fg">{o.name ?? o.product_code.replace(/_/g, ' ')}</td>
                  <td className={o.premium.amount === lowest ? 'font-semibold text-emerald-300' : ''}>
                    {formatMoney(o.premium)}
                    {o.premium.amount === lowest && <span className="ml-2 text-[10px] uppercase tracking-wider">lowest</span>}
                  </td>
                  <td>
                    <StatusBadge status={o.decision} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    }

    case 'policies':
      return (
        <ul className={`${shell} divide-y divide-white/[0.06] py-1`}>
          {card.items.map((p) => (
            <Row key={p.id}>
              <span>
                <Link to={`/policies/${p.id}`} className="font-medium text-accent hover:underline">
                  {p.policy_number ?? p.product_code}
                </Link>
                <span className="block text-xs text-fg-muted">
                  {p.product_code.replace(/_/g, ' ')} · {formatMoney(p.sum_insured).replace(/\.00$/, '')} cover · ends {formatDate(p.end_date)}
                </span>
              </span>
              <StatusBadge status={p.status} />
            </Row>
          ))}
        </ul>
      );

    case 'claim': {
      const c = card.claim;
      return (
        <div className={shell}>
          <div className="flex items-start justify-between gap-3">
            <div>
              <Link to={`/claims/${c.id}`} className="font-display text-lg font-semibold text-accent hover:underline">
                {c.claim_number}
              </Link>
              <p className="text-xs text-fg-muted">
                Claimed {formatMoney(c.claimed_amount)}
                {c.approved_amount ? ` · approved ${formatMoney(c.approved_amount)}` : ''}
              </p>
            </div>
            <StatusBadge status={c.status} />
          </div>
          {c.history && c.history.length > 0 && (
            <ol className="relative mt-3 ml-1.5 space-y-2 border-l border-white/10 pl-4 text-xs">
              {c.history.map((h, i) => (
                <li key={i} className="relative">
                  <span className="absolute -left-[1.3rem] top-1 h-2 w-2 rounded-full bg-indigo-400" />
                  <span className="font-medium text-fg-soft">{h.to_status.replace(/_/g, ' ')}</span>
                  <span className="text-fg-muted"> · {formatDate(h.at)}</span>
                  {h.comment && <p className="text-fg-muted">{h.comment}</p>}
                </li>
              ))}
            </ol>
          )}
        </div>
      );
    }

    case 'payments':
      return (
        <ul className={`${shell} divide-y divide-white/[0.06] py-1`}>
          {card.items.map((p) => (
            <Row key={p.id}>
              <span>
                <span className="font-medium text-fg">{formatMoney(p.amount)}</span>
                <span className="block text-xs text-fg-muted">{formatDate(p.paid_at)}</span>
              </span>
              <StatusBadge status={p.status} />
            </Row>
          ))}
        </ul>
      );

    case 'profile':
      return (
        <div className={`${shell} flex items-center justify-between gap-3`}>
          <div>
            <p className="font-medium text-fg">{card.profile.full_name}</p>
            {card.profile.email && <p className="text-xs text-fg-muted">{card.profile.email}</p>}
          </div>
          <span className="flex items-center gap-2 text-xs text-fg-muted">
            KYC <StatusBadge status={card.profile.kyc_status} />
          </span>
        </div>
      );

    case 'action_result':
      return (
        <div className="relative overflow-hidden rounded-2xl border border-emerald-400/25 bg-emerald-400/[0.07] p-4">
          <div className="flex items-start gap-3">
            <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-emerald-400/20 text-emerald-300">
              <Icon name="check" className="h-4 w-4" />
            </span>
            <div className="min-w-0">
              <p className="font-medium text-emerald-100">{card.title}</p>
              <p className="mt-0.5 text-sm text-emerald-100/80">{card.summary}</p>
              {card.link && (
                <Link to={card.link.to} className="btn btn-primary btn-sm mt-3">
                  {card.link.label}
                  <Icon name="arrow" className="h-3.5 w-3.5" />
                </Link>
              )}
            </div>
          </div>
        </div>
      );

    default:
      return null;
  }
}
