import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { paymentsApi } from '../../api/endpoints';
import { PaymentsTable } from '../../components/PaymentsTable';
import { Card, PageHeader, Pager } from '../../components/ui';
import { QueryState } from '../../components/ui/QueryState';

const STATUSES = ['', 'PENDING', 'SUCCEEDED', 'FAILED', 'REFUNDED', 'PARTIALLY_REFUNDED'];

export function AdminPaymentsPage() {
  const [status, setStatus] = useState('');
  const [page, setPage] = useState(1);
  const payments = useQuery({
    queryKey: ['admin', 'payments', status, page],
    queryFn: () => paymentsApi.list({ status, page, per_page: 20 }),
  });
  return (
    <div>
      <PageHeader
        title="Payments"
        subtitle="Simulated transactions."
        actions={
          <>
            <label htmlFor="pay_status" className="sr-only">
              Status
            </label>
            <select
              id="pay_status"
              className="input w-48"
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
          </>
        }
      />
      <Card>
        <QueryState query={payments} isEmpty={(d) => d.items.length === 0} empty="No payments found.">
          {(d) => (
            <>
              <PaymentsTable payments={d.items} showCustomer />
              <Pager page={d.page} pages={d.pages} onChange={setPage} />
            </>
          )}
        </QueryState>
      </Card>
    </div>
  );
}
