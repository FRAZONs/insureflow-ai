import type { Payment } from '../api/types';
import { formatDate } from '../lib/dates';
import { formatMoney } from '../lib/money';
import { StatusBadge, TableWrap } from './ui';

export function PaymentsTable({ payments, showCustomer = false }: { payments: Payment[]; showCustomer?: boolean }) {
  return (
    <TableWrap>
      <table className="table">
        <thead>
          <tr>
            <th scope="col">Date</th>
            {showCustomer && <th scope="col">Customer</th>}
            <th scope="col">Type</th>
            <th scope="col">Amount</th>
            <th scope="col">Card</th>
            <th scope="col">Status</th>
            <th scope="col">Policy</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-white/[0.06]">
          {payments.map((p) => (
            <tr key={p.id}>
              <td>{formatDate(p.paid_at ?? p.created_at)}</td>
              {showCustomer && <td className="font-mono text-xs">{p.customer_id?.slice(0, 8) ?? '—'}</td>}
              <td>{p.type ?? 'PREMIUM'}</td>
              <td>{formatMoney(p.amount)}</td>
              <td>{p.last4 ? `${p.brand ?? ''} •••• ${p.last4}` : '—'}</td>
              <td>
                <StatusBadge status={p.status} />
                {p.failure_reason && <span className="block text-xs text-fg-muted">{p.failure_reason}</span>}
              </td>
              <td className="font-mono text-xs">{p.policy_id?.slice(0, 8) ?? '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableWrap>
  );
}
