import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useParams } from 'react-router-dom';
import { claimsApi } from '../../api/endpoints';
import type { Claim, ClaimStatus } from '../../api/types';
import { ClaimDocuments } from '../../components/ClaimDocuments';
import { ClaimInsightsPanel } from '../../components/ClaimInsightsPanel';
import { ClaimReviewPanel } from '../../components/ClaimReviewPanel';
import { ClaimTimeline } from '../../components/ClaimTimeline';
import { Button, Card, DescriptionList, Field, Notice, PageHeader, Pager, StatusBadge } from '../../components/ui';
import { ErrorMessage, QueryState } from '../../components/ui/QueryState';
import { formatDate } from '../../lib/dates';
import { formatMoney, paiseToRupees, toMoney } from '../../lib/money';
import { ClaimsTable } from '../client/ClaimsPages';

const STATUSES = ['SUBMITTED', 'UNDER_REVIEW', 'APPROVED', 'REJECTED', 'SETTLED', ''];

/** Valid admin transitions (FR-CLM-03). APPROVED → SETTLED happens via the payout event, not the UI. */
const NEXT: Partial<Record<ClaimStatus, ClaimStatus[]>> = {
  SUBMITTED: ['UNDER_REVIEW'],
  UNDER_REVIEW: ['APPROVED', 'REJECTED'],
};

export function AdminClaimsPage() {
  const [status, setStatus] = useState('SUBMITTED');
  const [page, setPage] = useState(1);
  const claims = useQuery({
    queryKey: ['admin', 'claims', status, page],
    queryFn: () => claimsApi.list({ status, page, per_page: 20 }),
  });
  return (
    <div>
      <PageHeader
        title="Claims review"
        actions={
          <>
            <label htmlFor="admin_claim_status" className="sr-only">
              Status
            </label>
            <select
              id="admin_claim_status"
              className="input w-44"
              value={status}
              onChange={(e) => {
                setStatus(e.target.value);
                setPage(1);
              }}
            >
              {STATUSES.map((s) => (
                <option key={s} value={s}>
                  {s ? s.replace(/_/g, ' ') : 'All'}
                </option>
              ))}
            </select>
          </>
        }
      />
      <Card>
        <QueryState query={claims} isEmpty={(d) => d.items.length === 0} empty="No claims in this state.">
          {(d) => (
            <>
              <ClaimsTable claims={d.items} linkBase="/admin/claims" />
              <Pager page={d.page} pages={d.pages} onChange={setPage} />
            </>
          )}
        </QueryState>
      </Card>
    </div>
  );
}

export function AdminClaimDetailPage() {
  const { id = '' } = useParams();
  const claim = useQuery({ queryKey: ['claim', id], queryFn: () => claimsApi.get(id) });
  return (
    <div>
      <PageHeader title="Claim review" actions={<Link to="/admin/claims" className="text-sm text-accent hover:underline">← Claims</Link>} />
      <QueryState query={claim}>
        {(c) => (
          <div className="grid gap-4 xl:grid-cols-2">
            <Card title={c.claim_number}>
              <DescriptionList
                items={[
                  ['Status', <StatusBadge key="s" status={c.status} />],
                  ['Type', c.claim_type],
                  ['Incident date', formatDate(c.incident_date)],
                  ['Claimed', formatMoney(c.claimed_amount)],
                  ['Approved', c.approved_amount ? formatMoney(c.approved_amount) : '—'],
                  ['Customer', <span key="c" className="font-mono text-xs">{c.customer_id}</span>],
                  ['Policy', <span key="p" className="font-mono text-xs">{c.policy_id}</span>],
                ]}
              />
              <p className="mt-3 whitespace-pre-wrap text-sm text-fg-soft">{c.description}</p>
              <StatusActions claim={c} />
            </Card>
            <Card title="Status history">
              <ClaimTimeline claim={c} />
            </Card>
            <Card title={`Supporting documents (${c.documents?.length ?? 0})`} className="xl:col-span-2">
              <ClaimDocuments claim={c} />
            </Card>
            <Card title="Policy timeline and risk signals" className="xl:col-span-2">
              <ClaimInsightsPanel claimId={c.id} />
            </Card>
            <Card title="AI review (advisory)" className="xl:col-span-2">
              <ClaimReviewPanel claimId={c.id} />
            </Card>
          </div>
        )}
      </QueryState>
    </div>
  );
}

function StatusActions({ claim: c }: { claim: Claim }) {
  const qc = useQueryClient();
  const [comment, setComment] = useState('');
  const [approved, setApproved] = useState(String(paiseToRupees(c.claimed_amount.amount)));
  const [localError, setLocalError] = useState<string | null>(null);
  const update = useMutation({
    mutationFn: (status: ClaimStatus) =>
      claimsApi.setStatus(c.id, {
        status,
        comment: comment.trim(),
        ...(status === 'APPROVED' ? { approved_amount: toMoney(approved) } : {}),
      }),
    onSuccess: () => {
      setComment('');
      qc.invalidateQueries({ queryKey: ['claim', c.id] });
      qc.invalidateQueries({ queryKey: ['admin', 'claims'] });
    },
  });
  const next = NEXT[c.status] ?? [];
  if (next.length === 0) {
    return (
      <p className="mt-4 text-sm text-fg-muted">
        {c.status === 'APPROVED' ? 'Awaiting simulated payout; the claim settles automatically.' : 'No further actions.'}
      </p>
    );
  }

  const run = (status: ClaimStatus) => {
    setLocalError(null);
    if (status === 'REJECTED' && comment.trim().length < 3) return setLocalError('A reason is required to reject.');
    if (status === 'APPROVED') {
      const amt = Number(approved);
      if (!Number.isFinite(amt) || amt <= 0) return setLocalError('Enter an approved amount.');
      if (toMoney(amt).amount > c.claimed_amount.amount) return setLocalError('Approved amount cannot exceed the claimed amount.');
    }
    update.mutate(status);
  };

  return (
    <div className="mt-4 space-y-3 border-t border-white/10 pt-4">
      {localError && (
        <p role="alert" className="text-sm text-rose-300">
          {localError}
        </p>
      )}
      <ErrorMessage error={update.error} />
      {update.isSuccess && <Notice tone="success">Status updated.</Notice>}
      <Field id="claim_comment" label="Comment">
        <textarea id="claim_comment" rows={2} className="input" value={comment} onChange={(e) => setComment(e.target.value)} />
      </Field>
      {next.includes('APPROVED') && (
        <Field id="approved_amount" label="Approved amount (₹)" hint={`Claimed: ${formatMoney(c.claimed_amount)}`}>
          <input id="approved_amount" type="number" min={1} step="0.01" className="input" value={approved} onChange={(e) => setApproved(e.target.value)} />
        </Field>
      )}
      <div className="flex flex-wrap gap-2">
        {next.map((s) => (
          <Button
            key={s}
            variant={s === 'REJECTED' ? 'danger' : 'primary'}
            onClick={() => run(s)}
            loading={update.isPending && update.variables === s}
          >
            {s === 'UNDER_REVIEW' ? 'Start review' : s === 'APPROVED' ? 'Approve' : 'Reject'}
          </Button>
        ))}
      </div>
    </div>
  );
}
