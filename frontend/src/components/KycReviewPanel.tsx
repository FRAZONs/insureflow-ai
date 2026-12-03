import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { kycReviewsApi, type KycReview } from '../api/agent';
import { formatDateTime } from '../lib/dates';
import { CHECK_STYLE, FINDING_STYLE } from './ClaimReviewPanel';
import { Button, Notice, StatusBadge } from './ui';
import { ErrorMessage, QueryState } from './ui/QueryState';

const MATCH_STYLE: Record<string, string> = {
  YES: 'text-emerald-300',
  NO: 'text-rose-300',
  UNCLEAR: 'text-amber-300',
  NOT_SHOWN: 'text-fg-faint',
};

function Match({ label, value }: { label: string; value: string }) {
  return (
    <span className="mr-3 whitespace-nowrap">
      {label} <span className={MATCH_STYLE[value] ?? ''}>{value.replace('_', ' ').toLowerCase()}</span>
    </span>
  );
}

/**
 * Advisory AI check of a customer's KYC documents (FR-AI-16, ADR-23). Read-only: the Verify / Reject buttons on
 * this page stay the only way to decide, and nothing here pre-fills them.
 */
export function KycReviewPanel({ customerId }: { customerId: string }) {
  const qc = useQueryClient();
  const review = useQuery({
    queryKey: ['kyc-review', customerId],
    queryFn: () => kycReviewsApi.get(customerId),
    refetchInterval: (q) => (q.state.data?.pending ? 5000 : false),
  });
  const rerun = useMutation({
    mutationFn: () => kycReviewsApi.rerun(customerId),
    onSuccess: (state) => qc.setQueryData(['kyc-review', customerId], state),
  });
  return (
    <div className="space-y-3">
      <ErrorMessage error={rerun.error} />
      <QueryState query={review}>
        {(state) => (
          <div className="space-y-3">
            {state.pending && <Notice tone="info">An AI document check is queued.</Notice>}
            {!state.latest && !state.pending && <p className="text-sm text-fg-muted">No AI document check yet.</p>}
            {state.latest && <KycDetails review={state.latest} />}
            <Button variant="secondary" onClick={() => rerun.mutate()} loading={rerun.isPending} disabled={Boolean(state.pending)}>
              Check again
            </Button>
          </div>
        )}
      </QueryState>
    </div>
  );
}

function KycDetails({ review: r }: { review: KycReview }) {
  if (r.status === 'FAILED') {
    return (
      <Notice tone="warning">
        The last AI document check failed ({r.error_code ?? 'unknown error'}) on {formatDateTime(r.created_at)}. Check
        the documents yourself, or ask for a new check.
      </Notice>
    );
  }
  return (
    <div className="space-y-3 text-sm">
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-fg-muted">AI suggests</span>
        <StatusBadge status={r.recommendation} />
        {r.confidence && <span className="text-xs text-fg-muted">{r.confidence.toLowerCase()} confidence</span>}
        <span className="text-xs text-fg-faint">
          {r.mode === 'ai' ? `read by ${r.model ?? 'AI model'}` : 'rule checks only'} · {formatDateTime(r.created_at)}
        </span>
      </div>
      <Notice tone="warning">{r.advisory}</Notice>
      {r.summary && <p className="text-fg-soft">{r.summary}</p>}
      {r.documents.some((d) => d.seen) && (
        <ul className="space-y-1">
          {r.documents
            .filter((d) => d.seen)
            .map((d) => (
              <li key={d.ref} className="text-fg-soft">
                <span className="font-mono text-xs">{d.ref}</span> {d.document_type.replace(/_/g, ' ').toLowerCase()}:{' '}
                <Match label="name" value={d.seen!.name_match} />
                <Match label="birth date" value={d.seen!.dob_match} />
                <Match label="address" value={d.seen!.address_match} />
                {d.seen!.number_last4 && <span className="mr-3">number ends {d.seen!.number_last4}</span>}
                {d.seen!.expiry_date && <span className="mr-3">expires {d.seen!.expiry_date}</span>}
                {d.seen!.edit_signs.length > 0 && (
                  <span className="text-rose-300">possible editing: {d.seen!.edit_signs.join('; ')}</span>
                )}
              </li>
            ))}
        </ul>
      )}
      {r.findings.length > 0 && (
        <ul className="space-y-1">
          {r.findings.map((f, i) => (
            <li key={i}>
              <span className={`font-medium ${FINDING_STYLE[f.type] ?? ''}`}>{f.type.toLowerCase()}</span>{' '}
              <span className="text-fg-soft">{f.text}</span>{' '}
              <span className="font-mono text-xs text-fg-faint">[{f.evidence.join(', ')}]</span>
            </li>
          ))}
        </ul>
      )}
      <ul className="space-y-1">
        {r.rule_checks.map((c) => (
          <li key={c.id}>
            <span className={`font-mono text-xs ${CHECK_STYLE[c.status] ?? ''}`}>{c.status}</span>{' '}
            <span className="text-fg-soft">{c.label}:</span> <span className="text-fg-muted">{c.detail}</span>
          </li>
        ))}
      </ul>
      {r.sources.length > 0 && (
        <p className="text-xs text-fg-faint">Guidelines: {r.sources.map((s) => `[${s.citation}] ${s.title}`).join(' · ')}</p>
      )}
      {r.guard_notes.length > 0 && (
        <ul className="list-disc pl-5 text-xs text-amber-200/80">
          {r.guard_notes.map((n, i) => (
            <li key={i}>{n}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
