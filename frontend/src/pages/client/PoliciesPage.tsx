import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useParams } from 'react-router-dom';
import { policiesApi } from '../../api/endpoints';
import type { Policy } from '../../api/types';
import { Button, Card, DescriptionList, Field, Notice, PageHeader, Pager, StatusBadge, TableWrap } from '../../components/ui';
import { ErrorMessage, QueryState } from '../../components/ui/QueryState';
import { ClaimTimingCard } from '../../components/ClaimTimingCard';
import { formatDate } from '../../lib/dates';
import { formatMoney } from '../../lib/money';

const STATUSES = ['', 'PENDING_REVIEW', 'PENDING_PAYMENT', 'ACTIVE', 'EXPIRED', 'CANCELLED', 'REJECTED'];

export function PoliciesPage() {
  const [status, setStatus] = useState('');
  const [page, setPage] = useState(1);
  const policies = useQuery({
    queryKey: ['policies', 'mine', status, page],
    queryFn: () => policiesApi.list({ status, page, per_page: 20 }),
  });
  return (
    <div>
      <PageHeader
        title="My policies"
        actions={
          <div className="w-48">
            <label htmlFor="status_filter" className="sr-only">
              Filter by status
            </label>
            <select
              id="status_filter"
              className="input"
              value={status}
              onChange={(e) => {
                setStatus(e.target.value);
                setPage(1);
              }}
            >
              {STATUSES.map((s) => (
                <option key={s} value={s}>
                  {s ? s.replace(/_/g, ' ') : 'All statuses'}
                </option>
              ))}
            </select>
          </div>
        }
      />
      <Card>
        <QueryState
          query={policies}
          isEmpty={(d) => d.items.length === 0}
          empty={
            <>
              No policies yet. <Link to="/quotes" className="text-accent underline">Get a quote</Link> to start.
            </>
          }
        >
          {(d) => (
            <>
              <TableWrap>
                <table className="table">
                  <thead>
                    <tr>
                      <th scope="col">Policy</th>
                      <th scope="col">Line</th>
                      <th scope="col">Cover</th>
                      <th scope="col">Premium</th>
                      <th scope="col">Status</th>
                      <th scope="col">Period</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.06]">
                    {d.items.map((p) => (
                      <tr key={p.id}>
                        <td>
                          <Link to={`/policies/${p.id}`} className="text-accent hover:underline">
                            {p.policy_number ?? p.product_code}
                          </Link>
                        </td>
                        <td>{p.product_line}</td>
                        <td>{formatMoney(p.sum_insured)}</td>
                        <td>{formatMoney(p.premium)}</td>
                        <td>
                          <StatusBadge status={p.status} />
                        </td>
                        <td>
                          {p.start_date ? `${formatDate(p.start_date)} → ${formatDate(p.end_date)}` : '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </TableWrap>
              <Pager page={d.page} pages={d.pages} onChange={setPage} />
            </>
          )}
        </QueryState>
      </Card>
    </div>
  );
}

export function PolicyDetailPage() {
  const { id = '' } = useParams();
  const policy = useQuery({ queryKey: ['policy', id], queryFn: () => policiesApi.get(id) });
  return (
    <div>
      <PageHeader title="Policy details" actions={<Link to="/policies" className="text-sm text-accent hover:underline">← All policies</Link>} />
      <QueryState query={policy}>{(p) => <PolicyDetail policy={p} />}</QueryState>
    </div>
  );
}

function PolicyDetail({ policy: p }: { policy: Policy }) {
  const qc = useQueryClient();
  const [showCancel, setShowCancel] = useState(false);
  const [reason, setReason] = useState('');
  const cancel = useMutation({
    mutationFn: () => policiesApi.cancel(p.id, reason.trim()),
    onSuccess: (updated) => {
      if (updated) qc.setQueryData(['policy', p.id], updated);
      qc.invalidateQueries({ queryKey: ['policy', p.id] });
      qc.invalidateQueries({ queryKey: ['policies'] });
      setShowCancel(false);
    },
  });
  const cancellable = p.status === 'PENDING_PAYMENT' || p.status === 'ACTIVE';

  return (
    <div className="space-y-4">
      {p.status === 'PENDING_REVIEW' && <Notice tone="warning">Your application is awaiting underwriter review.</Notice>}
      {p.status === 'PENDING_PAYMENT' && (
        <Notice>
          Your policy is ready. Pay the premium to activate it.{' '}
          <Link to={`/policies/${p.id}/pay`} className="font-medium underline">
            Pay {formatMoney(p.premium)}
          </Link>
        </Notice>
      )}
      <Card title={p.policy_number ?? 'Policy application'}>
        <DescriptionList
          items={[
            ['Status', <StatusBadge key="s" status={p.status} />],
            ['Product', p.product_code],
            ['Line', p.product_line],
            ['Sum insured', formatMoney(p.sum_insured)],
            ['Premium', formatMoney(p.premium)],
            ['Term', `${p.term_years} year${p.term_years > 1 ? 's' : ''}`],
            ['Start date', formatDate(p.start_date)],
            ['End date', formatDate(p.end_date)],
          ]}
        />
        <div className="mt-4 flex flex-wrap gap-2">
          {p.status === 'PENDING_PAYMENT' && (
            <Link to={`/policies/${p.id}/pay`} className="btn btn-primary">
              Pay now
            </Link>
          )}
          {p.status === 'ACTIVE' && (
            <Link to={`/claims/new?policy=${p.id}`} className="btn btn-secondary">
              File a claim
            </Link>
          )}
          {cancellable && !showCancel && (
            <Button variant="secondary" onClick={() => setShowCancel(true)}>
              Cancel policy
            </Button>
          )}
        </div>
      </Card>
      {p.start_date && <ClaimTimingCard productCode={p.product_code} startDate={p.start_date} />}
      {showCancel && (
        <Card title="Cancel policy">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (reason.trim().length >= 3) cancel.mutate();
            }}
            className="space-y-3"
          >
            <ErrorMessage error={cancel.error} />
            {p.status === 'ACTIVE' && (
              <Notice tone="warning">
                Cancelling within the free-look period gives a full refund; after that the refund is pro-rata minus an admin fee.
              </Notice>
            )}
            <Field id="cancel_reason" label="Reason for cancellation">
              <textarea id="cancel_reason" className="input" rows={3} required minLength={3} value={reason} onChange={(e) => setReason(e.target.value)} />
            </Field>
            <div className="flex gap-2">
              <Button type="submit" variant="danger" loading={cancel.isPending} disabled={reason.trim().length < 3}>
                Confirm cancellation
              </Button>
              <Button variant="secondary" onClick={() => setShowCancel(false)}>
                Keep policy
              </Button>
            </div>
          </form>
        </Card>
      )}
    </div>
  );
}
