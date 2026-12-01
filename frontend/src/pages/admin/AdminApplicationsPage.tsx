import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { policiesApi } from '../../api/endpoints';
import type { Policy } from '../../api/types';
import { Button, Card, Notice, PageHeader, Pager, StatusBadge, TableWrap } from '../../components/ui';
import { ErrorMessage, QueryState } from '../../components/ui/QueryState';
import { formatDate } from '../../lib/dates';
import { formatMoney } from '../../lib/money';

const STATUSES = ['PENDING_REVIEW', 'PENDING_PAYMENT', 'ACTIVE', 'REJECTED', 'CANCELLED', 'EXPIRED', ''];

export function AdminApplicationsPage() {
  const [status, setStatus] = useState('PENDING_REVIEW');
  const [page, setPage] = useState(1);
  const policies = useQuery({
    queryKey: ['admin', 'policies', status, page],
    queryFn: () => policiesApi.list({ status, page, per_page: 20 }),
  });
  return (
    <div>
      <PageHeader
        title="Policy applications"
        subtitle="Applications referred by underwriting need an approve/reject decision."
        actions={
          <>
            <label htmlFor="pol_status" className="sr-only">
              Status
            </label>
            <select
              id="pol_status"
              className="input w-48"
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
        <QueryState query={policies} isEmpty={(d) => d.items.length === 0} empty="No applications in this state.">
          {(d) => (
            <>
              <TableWrap>
                <table className="table">
                  <thead>
                    <tr>
                      <th scope="col">Policy</th>
                      <th scope="col">Customer</th>
                      <th scope="col">Cover</th>
                      <th scope="col">Premium</th>
                      <th scope="col">Status</th>
                      <th scope="col">Created</th>
                      <th scope="col">Decision</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.06]">
                    {d.items.map((p) => (
                      <ApplicationRow key={p.id} policy={p} />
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

function ApplicationRow({ policy: p }: { policy: Policy }) {
  const qc = useQueryClient();
  const [reason, setReason] = useState('');
  const decide = useMutation({
    mutationFn: (decision: 'APPROVE' | 'REJECT') => policiesApi.decide(p.id, decision, reason.trim()),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['admin', 'policies'] }),
  });
  return (
    <tr>
      <td>
        {p.product_code}
        <span className="block font-mono text-xs text-fg-muted">{p.policy_number ?? p.id.slice(0, 8)}</span>
      </td>
      <td className="font-mono text-xs">{p.customer_id.slice(0, 8)}</td>
      <td>{formatMoney(p.sum_insured)}</td>
      <td>{formatMoney(p.premium)}</td>
      <td>
        <StatusBadge status={p.status} />
      </td>
      <td>{formatDate(p.created_at)}</td>
      <td className="min-w-[14rem]">
        {p.status === 'PENDING_REVIEW' ? (
          <div className="space-y-2">
            <ErrorMessage error={decide.error} />
            {decide.isSuccess && <Notice tone="success">Saved.</Notice>}
            <label htmlFor={`reason-${p.id}`} className="sr-only">
              Reason
            </label>
            <input
              id={`reason-${p.id}`}
              className="input"
              placeholder="Reason"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
            <div className="flex gap-2">
              <Button onClick={() => decide.mutate('APPROVE')} loading={decide.isPending && decide.variables === 'APPROVE'}>
                Approve
              </Button>
              <Button
                variant="danger"
                disabled={reason.trim().length < 3}
                onClick={() => decide.mutate('REJECT')}
                loading={decide.isPending && decide.variables === 'REJECT'}
              >
                Reject
              </Button>
            </div>
          </div>
        ) : (
          <span className="text-fg-faint">—</span>
        )}
      </td>
    </tr>
  );
}
