import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { claimReviewsApi, type ClaimReview, type ClaimReviewState } from '../api/agent';
import { formatDateTime } from '../lib/dates';
import { formatMoney } from '../lib/money';
import { Button, Notice, StatusBadge } from './ui';
import { ErrorMessage, QueryState } from './ui/QueryState';

const RECOMMENDATION_LABEL: Record<string, string> = {
  ACCEPT: 'Accept',
  REJECT: 'Reject',
  INSUFFICIENT_EVIDENCE: 'Insufficient evidence',
};

export const FINDING_STYLE: Record<string, string> = {
  SUPPORTS: 'text-emerald-300',
  CONTRADICTS: 'text-rose-300',
  CONCERN: 'text-amber-300',
  MISSING: 'text-fg-muted',
};

export const CHECK_STYLE: Record<string, string> = {
  PASS: 'text-emerald-300',
  FAIL: 'text-rose-300',
  WARN: 'text-amber-300',
  INFO: 'text-fg-muted',
};

/**
 * Advisory AI review of a claim (FR-AI-13). Read-only: the admin's own Approve / Reject buttons stay the only way to
 * decide, and nothing here pre-fills them.
 */
export function ClaimReviewPanel({ claimId }: { claimId: string }) {
  const qc = useQueryClient();
  const review = useQuery({
    queryKey: ['claim-review', claimId],
    queryFn: () => claimReviewsApi.get(claimId),
    // Poll while a review is queued or running; stop once it is stored.
    refetchInterval: (q) => (q.state.data?.pending ? 5000 : false),
  });
  const rerun = useMutation({
    mutationFn: () => claimReviewsApi.rerun(claimId),
    onSuccess: (state) => qc.setQueryData(['claim-review', claimId], state),
  });
  return (
    <div className="space-y-3">
      <ErrorMessage error={rerun.error} />
      <QueryState query={review}>
        {(state) => <ReviewBody state={state} onRerun={() => rerun.mutate()} rerunning={rerun.isPending} />}
      </QueryState>
    </div>
  );
}

function ReviewBody({
  state,
  onRerun,
  rerunning,
}: {
  state: ClaimReviewState;
  onRerun: () => void;
  rerunning: boolean;
}) {
  const r = state.latest;
  return (
    <div className="space-y-4">
      {state.pending && (
        <Notice tone="info">
          A review is queued ({state.pending.trigger.replace(/[._]/g, ' ')}).
          {state.pending.last_error ? ` The last attempt failed (${state.pending.last_error}); it will be retried.` : ''}
        </Notice>
      )}
      {!r && !state.pending && <p className="text-sm text-fg-muted">No AI review yet.</p>}
      {r && <ReviewDetails review={r} />}
      <div className="flex flex-wrap items-center gap-3 border-t border-white/10 pt-3">
        <Button variant="secondary" onClick={onRerun} loading={rerunning} disabled={Boolean(state.pending)}>
          Review again
        </Button>
        {state.history.length > 1 && (
          <span className="text-xs text-fg-muted">{state.history.length} reviews kept for audit</span>
        )}
      </div>
    </div>
  );
}

function ReviewDetails({ review: r }: { review: ClaimReview }) {
  if (r.status === 'FAILED') {
    return (
      <Notice tone="warning">
        The last AI review failed ({r.error_code ?? 'unknown error'}) on {formatDateTime(r.created_at)}. Review the
        documents yourself, or ask for a new review.
      </Notice>
    );
  }
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-sm text-fg-muted">AI recommendation</span>
        <StatusBadge status={r.recommendation} />
        <span className="sr-only">{RECOMMENDATION_LABEL[r.recommendation ?? ''] ?? ''}</span>
        {r.confidence && <span className="text-xs text-fg-muted">{r.confidence.toLowerCase()} confidence</span>}
        {r.suggested_amount && (
          <span className="text-xs text-fg-muted">suggested amount {formatMoney(r.suggested_amount)}</span>
        )}
        <span className="text-xs text-fg-faint">
          {r.mode === 'ai' ? `read by ${r.model ?? 'AI model'}` : 'rule checks only'} · {formatDateTime(r.created_at)}
        </span>
      </div>
      <Notice tone="warning">{r.advisory}</Notice>
      {r.summary && <p className="text-sm text-fg-soft">{r.summary}</p>}

      {r.findings.length > 0 && (
        <section aria-label="Findings">
          <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-fg-muted">Findings</h3>
          <ul className="space-y-1.5 text-sm">
            {r.findings.map((f, i) => (
              <li key={i}>
                <span className={`font-medium ${FINDING_STYLE[f.type] ?? ''}`}>{f.type.toLowerCase()}</span>{' '}
                <span className="text-fg-soft">{f.text}</span>{' '}
                <span className="font-mono text-xs text-fg-faint">[{f.evidence.join(', ')}]</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section aria-label="Rule checks">
        <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-fg-muted">Rule checks</h3>
        <ul className="space-y-1 text-sm">
          {r.rule_checks.map((c) => (
            <li key={c.id}>
              <span className={`font-mono text-xs ${CHECK_STYLE[c.status] ?? ''}`}>{c.status}</span>{' '}
              <span className="text-fg-soft">{c.label}:</span> <span className="text-fg-muted">{c.detail}</span>
            </li>
          ))}
        </ul>
      </section>

      {r.documents.length > 0 && (
        <section aria-label="Documents reviewed">
          <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-fg-muted">Documents</h3>
          <ul className="space-y-1 text-sm text-fg-soft">
            {r.documents.map((d) => (
              <li key={d.ref}>
                <span className="font-mono text-xs">{d.ref}</span> {d.document_type.replace(/_/g, ' ').toLowerCase()} ·{' '}
                {d.read ? 'read' : `not read (${d.skipped_reason ?? 'skipped'})`}
              </li>
            ))}
          </ul>
        </section>
      )}

      {r.extracted_figures.length > 0 && (
        <section aria-label="Figures read from documents">
          <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-fg-muted">
            Figures read from documents (verify)
          </h3>
          <ul className="space-y-1 text-sm text-fg-soft">
            {r.extracted_figures.map((f, i) => (
              <li key={i}>
                <span className="font-mono text-xs">{f.document}</span> {f.label}:{' '}
                {formatMoney(Math.round(f.amount_rupees * 100))}
              </li>
            ))}
          </ul>
        </section>
      )}

      {r.missing_documents.length > 0 && (
        <p className="text-sm text-fg-muted">Would help to decide: {r.missing_documents.join('; ')}</p>
      )}
      {r.sources.length > 0 && (
        <p className="text-xs text-fg-faint">
          Policy wording: {r.sources.map((s) => `[${s.citation}] ${s.title} v${s.version}`).join(' · ')}
        </p>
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
