import type { Claim } from '../api/types';
import { formatDateTime } from '../lib/dates';
import { StatusBadge } from './ui';
import { EmptyState } from './ui/QueryState';

/** Status history timeline (FR-CLM-04). */
export function ClaimTimeline({ claim }: { claim: Claim }) {
  const history = claim.history ?? [];
  if (history.length === 0) return <EmptyState>No status history yet.</EmptyState>;
  return (
    <ol className="relative ml-2 border-l border-white/10">
      {history.map((h, i) => (
        <li key={h.id ?? i} className="mb-4 ml-4">
          <span className="absolute -left-1.5 mt-1.5 h-3 w-3 rounded-full border border-ink-950 bg-indigo-400 shadow-[0_0_12px_rgba(129,140,248,.8)]" aria-hidden />
          <p className="text-xs text-fg-muted">{formatDateTime(h.created_at ?? h.changed_at)}</p>
          <p className="text-sm">
            {h.from_status ? (
              <>
                <StatusBadge status={h.from_status} /> → <StatusBadge status={h.to_status} />
              </>
            ) : (
              <StatusBadge status={h.to_status} />
            )}
            {h.actor_role && <span className="ml-2 text-xs text-fg-muted">by {h.actor_role}</span>}
          </p>
          {h.comment && <p className="mt-1 text-sm text-fg-soft">{h.comment}</p>}
        </li>
      ))}
    </ol>
  );
}
