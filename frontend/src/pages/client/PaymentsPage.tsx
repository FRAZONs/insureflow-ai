import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { paymentsApi } from '../../api/endpoints';
import { useUser } from '../../auth/AuthContext';
import { PaymentsTable } from '../../components/PaymentsTable';
import { Card, PageHeader, Pager } from '../../components/ui';
import { QueryState } from '../../components/ui/QueryState';

export function PaymentsPage() {
  const user = useUser();
  const [page, setPage] = useState(1);
  const payments = useQuery({
    queryKey: ['payments', 'customer', user.id, 'all', page],
    queryFn: () => paymentsApi.listForCustomer(user.id, { page, per_page: 20 }),
  });
  return (
    <div>
      <PageHeader title="My payments" subtitle="All payments are simulated. No real money moves." />
      <Card>
        <QueryState query={payments} isEmpty={(d) => d.items.length === 0} empty="No payments yet.">
          {(d) => (
            <>
              <PaymentsTable payments={d.items} />
              <Pager page={d.page} pages={d.pages} onChange={setPage} />
            </>
          )}
        </QueryState>
      </Card>
    </div>
  );
}
