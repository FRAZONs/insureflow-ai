import { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import type { PendingAction } from '../../api/agent';
import { Button } from '../../components/ui';
import { Icon } from '../../components/ui/Icon';

function secondsLeft(expiresAt: string, now: number): number {
  return Math.max(0, Math.round((new Date(expiresAt).getTime() - now) / 1000));
}

function formatArg(value: unknown): string {
  if (value && typeof value === 'object' && 'amount' in (value as Record<string, unknown>)) {
    const m = value as { amount: number };
    return `₹${(m.amount / 100).toLocaleString('en-IN')}`;
  }
  return String(value);
}

/** A sensitive action the assistant proposed. Nothing runs until the user presses Confirm. */
export function ConfirmationCard({
  action,
  busy,
  onConfirm,
  onReject,
}: {
  action: PendingAction;
  busy: boolean;
  onConfirm: () => void;
  onReject: () => void;
}) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  const left = secondsLeft(action.expires_at, now);
  const expired = left <= 0;

  return (
    <motion.div
      initial={{ opacity: 0, y: 12, scale: 0.98 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ duration: 0.3 }}
      role="group"
      aria-label="Confirmation required"
      className="relative overflow-hidden rounded-2xl border border-amber-400/30 bg-amber-400/[0.07] p-4"
    >
      <span className="absolute inset-y-0 left-0 w-1 bg-amber-400" />
      <div className="flex items-start gap-3 pl-1">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-amber-400/20 text-amber-300">
          <Icon name="policies" className="h-5 w-5" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-xs font-medium uppercase tracking-wider text-amber-300">Needs your confirmation</p>
          <p className="mt-1 text-sm text-fg">{action.summary}</p>
          {action.args && Object.keys(action.args).length > 0 && (
            <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
              {Object.entries(action.args).map(([k, v]) => (
                <div key={k} className="contents">
                  <dt className="text-fg-muted">{k.replace(/_/g, ' ')}</dt>
                  <dd className="truncate text-fg-soft">{formatArg(v)}</dd>
                </div>
              ))}
            </dl>
          )}
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <Button onClick={onConfirm} loading={busy} disabled={expired} className="btn-sm">
              Confirm
            </Button>
            <Button variant="secondary" onClick={onReject} disabled={busy} className="btn-sm">
              Cancel
            </Button>
            <span className="ml-auto text-xs text-fg-muted" aria-live="polite">
              {expired ? 'Expired. Ask me again to restart.' : `Expires in ${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`}
            </span>
          </div>
        </div>
      </div>
    </motion.div>
  );
}
