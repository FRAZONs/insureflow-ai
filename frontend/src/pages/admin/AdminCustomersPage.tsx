import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { openAuthenticatedFile } from '../../api/client';
import { customersApi } from '../../api/endpoints';
import type { Customer } from '../../api/types';
import { Button, Card, DescriptionList, Field, Notice, PageHeader, Pager, StatusBadge, TableWrap } from '../../components/ui';
import { ErrorMessage, QueryState } from '../../components/ui/QueryState';
import { KycReviewPanel } from '../../components/KycReviewPanel';
import { formatDate } from '../../lib/dates';

const KYC = ['PENDING', 'NOT_STARTED', 'VERIFIED', 'REJECTED', ''];

export function AdminCustomersPage() {
  const [status, setStatus] = useState('PENDING');
  const [q, setQ] = useState('');
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<string | null>(null);
  const customers = useQuery({
    queryKey: ['admin', 'customers', status, q, page],
    queryFn: () => customersApi.list({ kyc_status: status, q, page, per_page: 20 }),
  });

  return (
    <div className="space-y-4">
      <PageHeader title="Customers & KYC review" />
      <div className="flex flex-wrap gap-2">
        <div>
          <label htmlFor="kyc_filter" className="label">
            KYC status
          </label>
          <select
            id="kyc_filter"
            className="input w-44"
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setPage(1);
            }}
          >
            {KYC.map((s) => (
              <option key={s} value={s}>
                {s ? s.replace(/_/g, ' ') : 'All'}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="customer_search" className="label">
            Search
          </label>
          <input
            id="customer_search"
            className="input w-56"
            placeholder="Name or email"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setPage(1);
            }}
          />
        </div>
      </div>
      <div className="grid gap-4 xl:grid-cols-2">
        <Card title="Customers">
          <QueryState query={customers} isEmpty={(d) => d.items.length === 0} empty="No customers match.">
            {(d) => (
              <>
                <TableWrap>
                  <table className="table">
                    <thead>
                      <tr>
                        <th scope="col">Name</th>
                        <th scope="col">Email</th>
                        <th scope="col">KYC</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.06]">
                      {d.items.map((c) => (
                        <tr key={c.id} className={selected === c.id ? 'bg-indigo-400/10' : ''}>
                          <td>
                            <button type="button" className="text-left text-accent hover:underline" onClick={() => setSelected(c.id)}>
                              {c.full_name}
                            </button>
                          </td>
                          <td>{c.email}</td>
                          <td>
                            <StatusBadge status={c.kyc_status} />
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
        {selected ? <CustomerReview id={selected} /> : (
          <Card title="Review">
            <p className="text-sm text-fg-muted">Select a customer to review their documents.</p>
          </Card>
        )}
      </div>
    </div>
  );
}

function CustomerReview({ id }: { id: string }) {
  const customer = useQuery({ queryKey: ['admin', 'customer', id], queryFn: () => customersApi.get(id) });
  return (
    <Card title="Review">
      <QueryState query={customer}>{(c) => <ReviewBody customer={c} />}</QueryState>
    </Card>
  );
}

function ReviewBody({ customer: c }: { customer: Customer }) {
  const qc = useQueryClient();
  const [reason, setReason] = useState('');
  const [fileError, setFileError] = useState<unknown>(null);
  const decide = useMutation({
    mutationFn: (status: 'VERIFIED' | 'REJECTED') => customersApi.setKyc(c.id, status, reason.trim()),
    onSuccess: () => {
      setReason('');
      qc.invalidateQueries({ queryKey: ['admin', 'customer', c.id] });
      qc.invalidateQueries({ queryKey: ['admin', 'customers'] });
    },
  });
  const docs = c.documents ?? [];

  return (
    <div className="space-y-3">
      <DescriptionList
        items={[
          ['Name', c.full_name],
          ['Email', c.email],
          ['Phone', c.phone ?? '—'],
          ['Date of birth', formatDate(c.date_of_birth)],
          ['KYC', <StatusBadge key="k" status={c.kyc_status} />],
        ]}
      />
      <h3 className="font-medium text-fg">Documents</h3>
      <ErrorMessage error={fileError} />
      {docs.length === 0 ? (
        <p className="text-sm text-fg-muted">No documents uploaded.</p>
      ) : (
        <ul className="divide-y divide-white/[0.06] text-sm">
          {docs.map((d) => (
            <li key={d.id} className="flex items-center justify-between gap-2 py-2">
              <span>
                {d.doc_type}
                {d.id_number_masked ? ` · ${d.id_number_masked}` : ''} <span className="text-fg-muted">{formatDate(d.uploaded_at ?? d.created_at)}</span>
              </span>
              <Button
                variant="ghost"
                onClick={() => {
                  setFileError(null);
                  openAuthenticatedFile(customersApi.documentPath(c.id, d.id)).catch(setFileError);
                }}
              >
                View
              </Button>
            </li>
          ))}
        </ul>
      )}
      {docs.length > 0 && (
        <section aria-label="AI document check" className="rounded-lg border border-white/10 p-3">
          <h3 className="mb-2 font-medium text-fg">AI document check (advisory)</h3>
          <KycReviewPanel customerId={c.id} />
        </section>
      )}
      {decide.isSuccess && <Notice tone="success">KYC decision saved.</Notice>}
      <ErrorMessage error={decide.error} />
      {c.kyc_status !== 'VERIFIED' && (
        <>
          <Field id="kyc_reason" label="Reason / note (required to reject)">
            <textarea id="kyc_reason" rows={2} className="input" value={reason} onChange={(e) => setReason(e.target.value)} />
          </Field>
          <div className="flex gap-2">
            <Button onClick={() => decide.mutate('VERIFIED')} loading={decide.isPending && decide.variables === 'VERIFIED'}>
              Verify
            </Button>
            <Button
              variant="danger"
              disabled={reason.trim().length < 3}
              onClick={() => decide.mutate('REJECTED')}
              loading={decide.isPending && decide.variables === 'REJECTED'}
            >
              Reject
            </Button>
          </div>
        </>
      )}
    </div>
  );
}
