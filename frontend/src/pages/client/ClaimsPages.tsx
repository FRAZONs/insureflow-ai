import { useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { claimsApi, policiesApi } from '../../api/endpoints';
import type { Claim } from '../../api/types';
import { useUser } from '../../auth/AuthContext';
import { ClaimDocuments } from '../../components/ClaimDocuments';
import { ClaimTimeline } from '../../components/ClaimTimeline';
import { Button, Card, DescriptionList, Field, Notice, PageHeader, Pager, StatusBadge, TableWrap } from '../../components/ui';
import { ErrorMessage, QueryState } from '../../components/ui/QueryState';
import { formatDate, todayIso } from '../../lib/dates';
import { formatMoney, toMoney } from '../../lib/money';

// Assumed claim types (the contracts do not enumerate them; claims-service validates).
// Must match the claims-service enum exactly.
const CLAIM_TYPES = [
  'HOSPITALIZATION',
  'OUTPATIENT',
  'ACCIDENT',
  'DEATH',
  'DISABILITY',
  'CRITICAL_ILLNESS',
  'VEHICLE_DAMAGE',
  'THEFT',
  'THIRD_PARTY',
  'TRIP_CANCELLATION',
  'BAGGAGE_LOSS',
  'OTHER',
];
const claimTypeLabel = (t: string) => t.charAt(0) + t.slice(1).toLowerCase().replace(/_/g, ' ');
const STATUSES = ['', 'SUBMITTED', 'UNDER_REVIEW', 'APPROVED', 'REJECTED', 'SETTLED'];
const MAX_UPLOAD = 5 * 1024 * 1024;
const ALLOWED_TYPES = ['application/pdf', 'image/jpeg', 'image/png'];

export function ClaimsPage() {
  const user = useUser();
  const [status, setStatus] = useState('');
  const [page, setPage] = useState(1);
  const claims = useQuery({
    queryKey: ['claims', 'customer', user.id, status, page],
    queryFn: () => claimsApi.listForCustomer(user.id, { status, page, per_page: 20 }),
  });
  return (
    <div>
      <PageHeader
        title="My claims"
        actions={
          <>
            <label htmlFor="claim_status" className="sr-only">
              Filter by status
            </label>
            <select
              id="claim_status"
              className="input w-44"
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
            <Link to="/claims/new" className="btn btn-primary">
              File a claim
            </Link>
          </>
        }
      />
      <Card>
        <QueryState query={claims} isEmpty={(d) => d.items.length === 0} empty="You have not filed any claims.">
          {(d) => (
            <>
              <ClaimsTable claims={d.items} linkBase="/claims" />
              <Pager page={d.page} pages={d.pages} onChange={setPage} />
            </>
          )}
        </QueryState>
      </Card>
    </div>
  );
}

export function ClaimsTable({ claims, linkBase }: { claims: Claim[]; linkBase: string }) {
  return (
    <TableWrap>
      <table className="table">
        <thead>
          <tr>
            <th scope="col">Claim</th>
            <th scope="col">Type</th>
            <th scope="col">Incident</th>
            <th scope="col">Claimed</th>
            <th scope="col">Approved</th>
            <th scope="col">Status</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-white/[0.06]">
          {claims.map((c) => (
            <tr key={c.id}>
              <td>
                <Link to={`${linkBase}/${c.id}`} className="text-accent hover:underline">
                  {c.claim_number}
                </Link>
              </td>
              <td>{c.claim_type}</td>
              <td>{formatDate(c.incident_date)}</td>
              <td>{formatMoney(c.claimed_amount)}</td>
              <td>{c.approved_amount ? formatMoney(c.approved_amount) : '—'}</td>
              <td>
                <StatusBadge status={c.status} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableWrap>
  );
}

const claimSchema = z.object({
  policy_id: z.string().min(1, 'Select a policy'),
  claim_type: z.string().min(1, 'Select a claim type'),
  incident_date: z
    .string()
    .regex(/^\d{4}-\d{2}-\d{2}$/, 'Enter the incident date')
    .refine((v) => v <= todayIso(), 'The incident date cannot be in the future'),
  description: z.string().trim().min(10, 'Describe what happened (at least 10 characters)').max(2000),
  claimed_amount: z.coerce.number({ invalid_type_error: 'Enter an amount' }).positive('Amount must be greater than 0'),
});
type ClaimValues = z.infer<typeof claimSchema>;

export function NewClaimPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const policies = useQuery({
    queryKey: ['policies', 'mine', 'ACTIVE'],
    queryFn: () => policiesApi.list({ status: 'ACTIVE', per_page: 100 }),
  });
  const {
    register,
    handleSubmit,
    watch,
    formState: { errors },
  } = useForm<ClaimValues>({
    resolver: zodResolver(claimSchema),
    defaultValues: { policy_id: params.get('policy') ?? '', claim_type: '' },
  });

  const submit = useMutation({
    mutationFn: async (v: ClaimValues) => {
      const claim = await claimsApi.create({ ...v, claimed_amount: toMoney(v.claimed_amount) });
      let uploadError: unknown = null;
      if (file) {
        try {
          await claimsApi.uploadDocument(claim.id, file);
        } catch (e) {
          uploadError = e;
        }
      }
      return { claim, uploadError };
    },
    onSuccess: ({ claim, uploadError }) => {
      qc.invalidateQueries({ queryKey: ['claims'] });
      navigate(`/claims/${claim.id}`, { state: { uploadFailed: Boolean(uploadError) } });
    },
  });

  const onFile = (f: File | null) => {
    setFileError(null);
    setFile(null);
    if (!f) return;
    if (!ALLOWED_TYPES.includes(f.type)) return setFileError('Only PDF, JPEG or PNG files are allowed.');
    if (f.size > MAX_UPLOAD) return setFileError('The file must be 5 MB or smaller.');
    setFile(f);
  };

  const selected = policies.data?.items.find((p) => p.id === watch('policy_id'));

  return (
    <div>
      <PageHeader title="File a claim" actions={<Link to="/claims" className="text-sm text-accent hover:underline">← My claims</Link>} />
      <Card>
        <QueryState
          query={policies}
          isEmpty={(d) => d.items.length === 0}
          empty={
            <>
              You need an active policy to file a claim. <Link to="/policies" className="text-accent underline">View policies</Link>
            </>
          }
        >
          {(d) => (
            <form onSubmit={handleSubmit((v) => submit.mutate(v))} noValidate className="grid gap-4 sm:grid-cols-2">
              <div className="sm:col-span-2">
                <ErrorMessage error={submit.error} />
              </div>
              <Field id="policy_id" label="Policy" error={errors.policy_id?.message}>
                <select id="policy_id" className="input" {...register('policy_id')}>
                  <option value="">Select an active policy…</option>
                  {d.items.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.policy_number ?? p.product_code} · {p.product_line}
                    </option>
                  ))}
                </select>
              </Field>
              <Field id="claim_type" label="Claim type" error={errors.claim_type?.message}>
                <select id="claim_type" className="input" {...register('claim_type')}>
                  <option value="">Select…</option>
                  {CLAIM_TYPES.map((t) => (
                    <option key={t} value={t}>
                      {claimTypeLabel(t)}
                    </option>
                  ))}
                </select>
              </Field>
              <Field
                id="incident_date"
                label="Incident date"
                error={errors.incident_date?.message}
                hint={selected?.start_date ? `Cover: ${formatDate(selected.start_date)} → ${formatDate(selected.end_date)}` : undefined}
              >
                <input id="incident_date" type="date" max={todayIso()} className="input" {...register('incident_date')} />
              </Field>
              <Field
                id="claimed_amount"
                label="Claimed amount (₹)"
                error={errors.claimed_amount?.message}
                hint={selected ? `Sum insured: ${formatMoney(selected.sum_insured)}` : undefined}
              >
                <input id="claimed_amount" type="number" min={1} step="0.01" className="input" {...register('claimed_amount')} />
              </Field>
              <div className="sm:col-span-2">
                <Field id="description" label="What happened?" error={errors.description?.message}>
                  <textarea id="description" rows={4} className="input" {...register('description')} />
                </Field>
              </div>
              <div className="sm:col-span-2">
                <Field id="claim_file" label="Supporting document (optional; PDF, JPEG or PNG, max 5 MB)" error={fileError ?? undefined}>
                  <input
                    id="claim_file"
                    type="file"
                    accept="application/pdf,image/jpeg,image/png"
                    className="block w-full text-sm"
                    onChange={(e) => onFile(e.target.files?.[0] ?? null)}
                  />
                </Field>
              </div>
              <div className="sm:col-span-2">
                <Button type="submit" loading={submit.isPending}>
                  Submit claim
                </Button>
              </div>
            </form>
          )}
        </QueryState>
      </Card>
    </div>
  );
}

export function ClaimDetailPage() {
  const { id = '' } = useParams();
  const location = useLocation();
  const uploadFailed = (location.state as { uploadFailed?: boolean } | null)?.uploadFailed;
  const claim = useQuery({ queryKey: ['claim', id], queryFn: () => claimsApi.get(id) });
  return (
    <div className="space-y-4">
      <PageHeader title="Claim details" actions={<Link to="/claims" className="text-sm text-accent hover:underline">← My claims</Link>} />
      {uploadFailed && <Notice tone="warning">Your claim was filed, but the document upload failed. You can try again below.</Notice>}
      <QueryState query={claim}>{(c) => <ClaimDetail claim={c} />}</QueryState>
    </div>
  );
}

function ClaimDetail({ claim: c }: { claim: Claim }) {
  const qc = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const upload = useMutation({
    mutationFn: () => claimsApi.uploadDocument(c.id, file as File),
    onSuccess: () => {
      setFile(null);
      qc.invalidateQueries({ queryKey: ['claim', c.id] });
    },
  });
  const canUpload = c.status === 'SUBMITTED' || c.status === 'UNDER_REVIEW';
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <Card title={c.claim_number}>
        <DescriptionList
          items={[
            ['Status', <StatusBadge key="s" status={c.status} />],
            ['Type', c.claim_type],
            ['Incident date', formatDate(c.incident_date)],
            ['Claimed', formatMoney(c.claimed_amount)],
            ['Approved', c.approved_amount ? formatMoney(c.approved_amount) : '—'],
            ['Filed', formatDate(c.created_at)],
          ]}
        />
        <p className="mt-3 whitespace-pre-wrap text-sm text-fg-soft">{c.description}</p>
        <p className="mt-2 text-sm">
          <Link to={`/policies/${c.policy_id}`} className="text-accent hover:underline">
            View policy
          </Link>
        </p>
        {c.documents && c.documents.length > 0 && (
          <div className="mt-3">
            <h3 className="mb-1 text-sm font-medium text-fg">Supporting documents</h3>
            <ClaimDocuments claim={c} />
          </div>
        )}
        {canUpload && (
          <form
            className="mt-4 space-y-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (file) upload.mutate();
            }}
          >
            <ErrorMessage error={upload.error} />
            {upload.isSuccess && <Notice tone="success">Document uploaded.</Notice>}
            <Field id="extra_doc" label="Add a supporting document">
              <input
                id="extra_doc"
                type="file"
                accept="application/pdf,image/jpeg,image/png"
                className="block w-full text-sm"
                onChange={(e) => {
                  const f = e.target.files?.[0] ?? null;
                  setFile(f && ALLOWED_TYPES.includes(f.type) && f.size <= MAX_UPLOAD ? f : null);
                }}
              />
            </Field>
            <Button type="submit" variant="secondary" disabled={!file} loading={upload.isPending}>
              Upload
            </Button>
          </form>
        )}
      </Card>
      <Card title="Status history">
        <ClaimTimeline claim={c} />
      </Card>
    </div>
  );
}
