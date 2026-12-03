import { useState, type FormEvent } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { customersApi } from '../../api/endpoints';
import { openAuthenticatedFile } from '../../api/client';
import type { Customer } from '../../api/types';
import { useUser } from '../../auth/AuthContext';
import { Button, Card, DescriptionList, Field, Notice, PageHeader, StatusBadge } from '../../components/ui';
import { ErrorMessage, QueryState } from '../../components/ui/QueryState';
import { useMyCustomer } from '../../hooks/useCustomer';
import { formatDate } from '../../lib/dates';
import { NUMBERED_DOC_TYPES, idNumberIssue, phoneIssue } from '../../lib/idPatterns';

const GENDERS = ['MALE', 'FEMALE', 'OTHER'] as const;
const INCOME_BANDS = ['BELOW_5L', '5L_10L', '10L_25L', 'ABOVE_25L'] as const;
const INCOME_LABELS: Record<string, string> = {
  BELOW_5L: 'Below ₹5 lakh',
  '5L_10L': '₹5–10 lakh',
  '10L_25L': '₹10–25 lakh',
  ABOVE_25L: 'Above ₹25 lakh',
};
const DOC_TYPES = [
  ['AADHAAR', 'Aadhaar'],
  ['PAN', 'PAN card'],
  ['PASSPORT', 'Passport'],
  ['DRIVING_LICENCE', 'Driving licence'],
] as const;
const MAX_UPLOAD = 5 * 1024 * 1024;
const ALLOWED_TYPES = ['application/pdf', 'image/jpeg', 'image/png'];

const profileSchema = z.object({
  full_name: z.string().trim().min(2, 'Enter your full name').max(120),
  email: z.string().trim().email('Enter a valid email'),
  phone: z
    .string()
    .trim()
    .superRefine((v, ctx) => {
      const issue = phoneIssue(v);
      if (issue) ctx.addIssue({ code: z.ZodIssueCode.custom, message: issue });
    }),
  date_of_birth: z
    .string()
    .regex(/^\d{4}-\d{2}-\d{2}$/, 'Enter your date of birth')
    .refine((v) => new Date(v) < new Date(), 'Date of birth must be in the past'),
  gender: z.enum(GENDERS, { errorMap: () => ({ message: 'Select a gender' }) }),
  smoker: z.boolean(),
  annual_income_band: z.enum(INCOME_BANDS, { errorMap: () => ({ message: 'Select an income band' }) }),
  occupation: z.string().trim().min(2, 'Enter your occupation').max(100),
  address: z.object({
    line1: z.string().trim().min(3, 'Enter address line 1').max(200),
    line2: z.string().trim().max(200).optional(),
    city: z.string().trim().min(2, 'Enter a city').max(100),
    state: z.string().trim().min(2, 'Enter a state').max(100),
    pincode: z.string().trim().regex(/^[1-9]\d{5}$/, 'Pincode must be 6 digits and not start with 0'),
  }),
});
type ProfileValues = z.infer<typeof profileSchema>;

export function ProfilePage() {
  const customer = useMyCustomer();
  return (
    <div className="space-y-4">
      <PageHeader title="Profile & KYC" subtitle="Your details are used for pricing and policy issuance." />
      <QueryState query={customer}>
        {(c) => (c === null ? <CreateProfile /> : <ExistingProfile customer={c} />)}
      </QueryState>
    </div>
  );
}

function CreateProfile() {
  const user = useUser();
  const qc = useQueryClient();
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<ProfileValues>({
    resolver: zodResolver(profileSchema),
    defaultValues: { full_name: user.full_name, email: user.email, phone: user.phone ?? '', smoker: false },
  });
  const create = useMutation({
    mutationFn: (v: ProfileValues) =>
      customersApi.create({ ...v, address: { ...v.address, line2: v.address.line2 || undefined } }),
    onSuccess: (c) => qc.setQueryData(['customer', user.id], c),
  });

  return (
    <Card title="Complete your profile">
      <form onSubmit={handleSubmit((v) => create.mutate(v))} noValidate className="grid gap-4 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <ErrorMessage error={create.error} />
        </div>
        <Field id="full_name" label="Full name" error={errors.full_name?.message}>
          <input id="full_name" className="input" {...register('full_name')} />
        </Field>
        <Field id="email" label="Email" error={errors.email?.message}>
          <input id="email" type="email" className="input" {...register('email')} />
        </Field>
        <Field id="phone" label="Phone" error={errors.phone?.message}>
          <input id="phone" type="tel" className="input" {...register('phone')} />
        </Field>
        <Field id="date_of_birth" label="Date of birth" error={errors.date_of_birth?.message}>
          <input id="date_of_birth" type="date" className="input" {...register('date_of_birth')} />
        </Field>
        <Field id="gender" label="Gender" error={errors.gender?.message}>
          <select id="gender" className="input" defaultValue="" {...register('gender')}>
            <option value="" disabled>
              Select…
            </option>
            {GENDERS.map((g) => (
              <option key={g} value={g}>
                {g.charAt(0) + g.slice(1).toLowerCase()}
              </option>
            ))}
          </select>
        </Field>
        <Field id="annual_income_band" label="Annual income" error={errors.annual_income_band?.message}>
          <select id="annual_income_band" className="input" defaultValue="" {...register('annual_income_band')}>
            <option value="" disabled>
              Select…
            </option>
            {INCOME_BANDS.map((b) => (
              <option key={b} value={b}>
                {INCOME_LABELS[b]}
              </option>
            ))}
          </select>
        </Field>
        <Field id="occupation" label="Occupation" error={errors.occupation?.message}>
          <input id="occupation" className="input" {...register('occupation')} />
        </Field>
        <div className="flex items-center gap-2 pt-6">
          <input id="smoker" type="checkbox" className="h-4 w-4" {...register('smoker')} />
          <label htmlFor="smoker" className="text-sm text-fg-soft">
            I smoke or use tobacco
          </label>
        </div>
        <h3 className="font-medium text-fg sm:col-span-2">Address</h3>
        <Field id="line1" label="Address line 1" error={errors.address?.line1?.message}>
          <input id="line1" className="input" {...register('address.line1')} />
        </Field>
        <Field id="line2" label="Address line 2 (optional)" error={errors.address?.line2?.message}>
          <input id="line2" className="input" {...register('address.line2')} />
        </Field>
        <Field id="city" label="City" error={errors.address?.city?.message}>
          <input id="city" className="input" {...register('address.city')} />
        </Field>
        <Field id="state" label="State" error={errors.address?.state?.message}>
          <input id="state" className="input" {...register('address.state')} />
        </Field>
        <Field id="pincode" label="Pincode" error={errors.address?.pincode?.message}>
          <input id="pincode" inputMode="numeric" className="input" {...register('address.pincode')} />
        </Field>
        <div className="sm:col-span-2">
          <Button type="submit" loading={create.isPending}>
            Save profile
          </Button>
        </div>
      </form>
    </Card>
  );
}

function ExistingProfile({ customer }: { customer: Customer }) {
  const [editing, setEditing] = useState(false);
  const address = customer.address ?? customer.addresses?.find((a) => a.is_primary) ?? customer.addresses?.[0];
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <Card title="Your details">
        {editing ? (
          <EditProfile customer={customer} onDone={() => setEditing(false)} />
        ) : (
          <>
            <DescriptionList
              items={[
                ['Name', customer.full_name],
                ['Email', customer.email],
                ['Phone', customer.phone ?? '—'],
                ['Date of birth', formatDate(customer.date_of_birth)],
                ['Gender', customer.gender],
                ['Smoker', customer.smoker ? 'Yes' : 'No'],
                ['Income', INCOME_LABELS[customer.annual_income_band] ?? customer.annual_income_band],
                ['Occupation', customer.occupation ?? '—'],
                [
                  'Address',
                  address
                    ? [address.line1, address.line2, address.city, address.state, address.pincode].filter(Boolean).join(', ')
                    : '—',
                ],
              ]}
            />
            <Button variant="secondary" className="mt-4" onClick={() => setEditing(true)}>
              Edit details
            </Button>
          </>
        )}
      </Card>
      <KycCard customer={customer} />
    </div>
  );
}

function EditProfile({ customer, onDone }: { customer: Customer; onDone: () => void }) {
  const qc = useQueryClient();
  const [form, setForm] = useState({
    full_name: customer.full_name,
    phone: customer.phone ?? '',
    occupation: customer.occupation ?? '',
    smoker: customer.smoker,
    annual_income_band: customer.annual_income_band,
  });
  const update = useMutation({
    mutationFn: () => customersApi.update(customer.id, form),
    onSuccess: (c) => {
      qc.setQueryData(['customer', customer.id], c);
      onDone();
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    update.mutate();
  };
  return (
    <form onSubmit={submit} className="space-y-3">
      <ErrorMessage error={update.error} />
      <Field id="edit_full_name" label="Full name">
        <input id="edit_full_name" className="input" required minLength={2} value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
      </Field>
      <Field id="edit_phone" label="Phone">
        <input id="edit_phone" className="input" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} />
      </Field>
      <Field id="edit_occupation" label="Occupation">
        <input id="edit_occupation" className="input" value={form.occupation} onChange={(e) => setForm({ ...form, occupation: e.target.value })} />
      </Field>
      <Field id="edit_income" label="Annual income">
        <select
          id="edit_income"
          className="input"
          value={form.annual_income_band}
          onChange={(e) => setForm({ ...form, annual_income_band: e.target.value as Customer['annual_income_band'] })}
        >
          {INCOME_BANDS.map((b) => (
            <option key={b} value={b}>
              {INCOME_LABELS[b]}
            </option>
          ))}
        </select>
      </Field>
      <div className="flex items-center gap-2">
        <input id="edit_smoker" type="checkbox" className="h-4 w-4" checked={form.smoker} onChange={(e) => setForm({ ...form, smoker: e.target.checked })} />
        <label htmlFor="edit_smoker" className="text-sm text-fg-soft">
          I smoke or use tobacco
        </label>
      </div>
      <div className="flex gap-2">
        <Button type="submit" loading={update.isPending}>
          Save
        </Button>
        <Button variant="secondary" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function KycCard({ customer }: { customer: Customer }) {
  const qc = useQueryClient();
  const [docType, setDocType] = useState<string>('PAN');
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [idNumber, setIdNumber] = useState('');
  const [idTouched, setIdTouched] = useState(false);
  const needsNumber = NUMBERED_DOC_TYPES.includes(docType);
  const idIssue = needsNumber ? idNumberIssue(docType, idNumber) : null;
  const upload = useMutation({
    mutationFn: () => customersApi.uploadDocument(customer.id, docType, file as File, needsNumber ? idNumber.trim() : undefined),
    onSuccess: () => {
      setFile(null);
      setIdNumber('');
      setIdTouched(false);
      qc.invalidateQueries({ queryKey: ['customer', customer.id] });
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

  const canUpload = customer.kyc_status !== 'VERIFIED';

  return (
    <Card title="KYC">
      <p className="mb-3 text-sm">
        Status: <StatusBadge status={customer.kyc_status} />
      </p>
      {customer.kyc_status === 'REJECTED' && (
        <Notice tone="warning">
          Your KYC was rejected{customer.kyc_reason ? `: ${customer.kyc_reason}` : '.'} Please upload a new document.
        </Notice>
      )}
      {customer.kyc_status === 'PENDING' && <Notice>Your documents are being reviewed.</Notice>}
      {customer.kyc_status === 'VERIFIED' && <Notice tone="success">Your identity is verified. You can apply for policies.</Notice>}

      {customer.documents && customer.documents.length > 0 && (
        <ul className="my-3 divide-y divide-white/[0.06] text-sm">
          {customer.documents.map((d) => (
            <li key={d.id} className="flex items-center justify-between gap-2 py-2">
              <span>
                {d.doc_type}
                {d.id_number_masked ? ` · ${d.id_number_masked}` : ''}{' '}
                <span className="text-fg-muted">{formatDate(d.uploaded_at ?? d.created_at)}</span>
              </span>
              <button
                type="button"
                className="text-accent hover:underline"
                onClick={() => openAuthenticatedFile(customersApi.documentPath(customer.id, d.id))}
              >
                View
              </button>
            </li>
          ))}
        </ul>
      )}

      {canUpload && (
        <form
          className="mt-3 space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            setIdTouched(true);
            if (file && !idIssue) upload.mutate();
          }}
        >
          <ErrorMessage error={upload.error} />
          {upload.isSuccess && <Notice tone="success">Document uploaded. KYC is now pending review.</Notice>}
          <Field id="doc_type" label="Document type">
            <select id="doc_type" className="input" value={docType} onChange={(e) => setDocType(e.target.value)}>
              {DOC_TYPES.map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </select>
          </Field>
          {needsNumber && (
            <Field
              id="kyc_id_number"
              label="Document number (only the last 4 characters are stored)"
              error={idTouched && idIssue ? idIssue : undefined}
            >
              <input
                id="kyc_id_number"
                className="input"
                autoComplete="off"
                value={idNumber}
                onChange={(e) => setIdNumber(e.target.value)}
                onBlur={() => setIdTouched(true)}
              />
            </Field>
          )}
          <Field id="kyc_file" label="File (PDF, JPEG or PNG, max 5 MB)" error={fileError ?? undefined}>
            <input
              id="kyc_file"
              type="file"
              accept="application/pdf,image/jpeg,image/png"
              className="block w-full text-sm"
              onChange={(e) => onFile(e.target.files?.[0] ?? null)}
            />
          </Field>
          <Button type="submit" disabled={!file || (idTouched && !!idIssue)} loading={upload.isPending}>
            Upload document
          </Button>
        </form>
      )}
    </Card>
  );
}
