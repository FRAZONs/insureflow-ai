import { useEffect, useRef, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useParams } from 'react-router-dom';
import { paymentsApi, policiesApi } from '../../api/endpoints';
import type { Payment, PaymentResponse, Policy } from '../../api/types';
import { Button, Card, DescriptionList, Field, Notice, PageHeader, StatusBadge, TableWrap } from '../../components/ui';
import { ErrorMessage, QueryState } from '../../components/ui/QueryState';
import { cardToToken, TEST_CARDS } from '../../lib/cards';
import { formatDate } from '../../lib/dates';
import { formatMoney } from '../../lib/money';
import { newIdempotencyKey } from '../../lib/uuid';

export function PayPage() {
  const { id = '' } = useParams();
  const policy = useQuery({ queryKey: ['policy', id], queryFn: () => policiesApi.get(id) });
  return (
    <div>
      <PageHeader title="Pay premium" actions={<Link to={`/policies/${id}`} className="text-sm text-accent hover:underline">← Policy</Link>} />
      <QueryState query={policy}>{(p) => <PayFlow policy={p} />}</QueryState>
    </div>
  );
}

/** Normalises POST /api/payments responses that are either flat or {payment, invoice_id}. */
function unwrapPayment(res: PaymentResponse): Partial<Payment> {
  const inner = res.payment ?? res;
  return { ...inner, invoice_id: res.invoice_id ?? inner.invoice_id ?? null };
}

function PayFlow({ policy }: { policy: Policy }) {
  const [paid, setPaid] = useState<Partial<Payment> | null>(null);
  if (paid) return <PaymentSuccess payment={paid} policyId={policy.id} />;
  if (policy.status !== 'PENDING_PAYMENT') {
    return (
      <Notice tone={policy.status === 'ACTIVE' ? 'success' : 'warning'}>
        This policy is <StatusBadge status={policy.status} /> and does not need a payment.
      </Notice>
    );
  }
  return <CardForm policy={policy} onPaid={setPaid} />;
}

function CardForm({ policy, onPaid }: { policy: Policy; onPaid: (p: Partial<Payment>) => void }) {
  const [card, setCard] = useState('');
  const [expiry, setExpiry] = useState('');
  const [cvc, setCvc] = useState('');
  const [name, setName] = useState('');
  const [formError, setFormError] = useState<string | null>(null);
  // One Idempotency-Key per attempt: reused when the user retries the same request body.
  const attempt = useRef<{ signature: string; key: string } | null>(null);

  const pay = useMutation({
    mutationFn: ({ body, key }: { body: Parameters<typeof paymentsApi.create>[0]; key: string }) => paymentsApi.create(body, key),
    onSuccess: (res) => onPaid(unwrapPayment(res)),
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setFormError(null);
    const tok = cardToToken(card);
    if (!tok) return setFormError('Use one of the test card numbers listed below.');
    if (!/^(0[1-9]|1[0-2])\/\d{2}$/.test(expiry)) return setFormError('Expiry must be MM/YY.');
    if (!/^\d{3,4}$/.test(cvc)) return setFormError('CVC must be 3 or 4 digits.');
    // Only the token, brand and last4 leave the browser. Never the card number, expiry or CVC.
    const body = { policy_id: policy.id, payment_token: tok.payment_token, brand: tok.brand, last4: tok.last4 };
    const signature = JSON.stringify(body);
    if (attempt.current?.signature !== signature) {
      attempt.current = { signature, key: newIdempotencyKey() };
    }
    pay.mutate({ body, key: attempt.current.key });
  };

  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <Card title="Simulated payment — no real money">
        <Notice tone="warning">
          This is a payment simulator. No real card is charged and the card number never leaves your browser.
        </Notice>
        <form onSubmit={submit} noValidate className="mt-3 space-y-3" autoComplete="off">
          {formError && (
            <p role="alert" className="text-sm text-rose-300">
              {formError}
            </p>
          )}
          <ErrorMessage error={pay.error} title="Payment failed" />
          <Field id="card_name" label="Name on card">
            <input id="card_name" className="input" value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <Field id="card_number" label="Card number">
            <input
              id="card_number"
              inputMode="numeric"
              className="input font-mono"
              placeholder="4242 4242 4242 4242"
              value={card}
              onChange={(e) => setCard(e.target.value)}
            />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field id="card_expiry" label="Expiry (MM/YY)">
              <input id="card_expiry" className="input" placeholder="12/30" value={expiry} onChange={(e) => setExpiry(e.target.value)} />
            </Field>
            <Field id="card_cvc" label="CVC">
              <input id="card_cvc" inputMode="numeric" className="input" placeholder="123" value={cvc} onChange={(e) => setCvc(e.target.value)} />
            </Field>
          </div>
          <Button type="submit" className="w-full" loading={pay.isPending}>
            Pay {formatMoney(policy.premium)}
          </Button>
        </form>
      </Card>
      <div className="space-y-5">
        <CardPreview number={card} name={name} expiry={expiry} />
      <Card title="Test cards">
        <TableWrap>
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Card number</th>
                <th scope="col">Outcome</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.06]">
              {TEST_CARDS.map((c) => (
                <tr key={c.number}>
                  <td className="font-mono">{c.number}</td>
                  <td>{c.outcome}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableWrap>
        <p className="mt-2 text-xs text-fg-muted">Use any future expiry and any 3-digit CVC.</p>
        <DescriptionList
          items={[
            ['Policy', policy.product_code],
            ['Amount due', formatMoney(policy.premium)],
          ]}
        />
      </Card>
      </div>
    </div>
  );
}

/** Decorative live preview of the card being typed. Nothing here is sent anywhere. */
function CardPreview({ number, name, expiry }: { number: string; name: string; expiry: string }) {
  const digits = number.replace(/\D/g, '').slice(0, 16).padEnd(16, '•');
  const groups = digits.match(/.{1,4}/g) ?? [];
  const brand = digits.startsWith('4') ? 'VISA' : 'CARD';
  return (
    <div className="animate-float-slow" aria-hidden>
      <div className="relative aspect-[1.586/1] w-full max-w-sm overflow-hidden rounded-2xl border border-white/20 bg-gradient-to-br from-indigo-500 via-violet-600 to-fuchsia-600 p-6 shadow-glow-lg">
        <div className="absolute -right-12 -top-14 h-56 w-56 rounded-full" style={{ background: 'radial-gradient(closest-side, rgba(103,232,249,.4), rgba(103,232,249,0))' }} />
        <div className="absolute -bottom-20 -left-12 h-56 w-56 rounded-full" style={{ background: 'radial-gradient(closest-side, rgba(240,171,252,.35), rgba(240,171,252,0))' }} />
        <div className="relative flex h-full flex-col justify-between text-white">
          <div className="flex items-center justify-between">
            <span className="h-8 w-11 rounded-md bg-gradient-to-br from-amber-200 to-amber-400/80" />
            <span className="text-sm font-semibold italic tracking-widest">{brand}</span>
          </div>
          <p className="font-mono text-xl tracking-[0.18em] sm:text-2xl">{groups.join(' ')}</p>
          <div className="flex items-end justify-between text-xs uppercase tracking-widest">
            <div>
              <p className="text-[10px] text-white/60">Card holder</p>
              <p className="mt-0.5 max-w-[11rem] truncate text-sm">{name || 'Your name'}</p>
            </div>
            <div className="text-right">
              <p className="text-[10px] text-white/60">Expires</p>
              <p className="mt-0.5 text-sm">{expiry || 'MM/YY'}</p>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

function PaymentSuccess({ payment, policyId }: { payment: Partial<Payment>; policyId: string }) {
  const qc = useQueryClient();
  const pending = payment.status === 'PENDING';
  const invoice = useQuery({
    queryKey: ['invoice', payment.invoice_id],
    queryFn: () => paymentsApi.invoice(payment.invoice_id as string),
    enabled: Boolean(payment.invoice_id),
  });
  // The policy is activated asynchronously (payment.succeeded event); poll until ACTIVE (max ~2 min).
  const startedAt = useRef(Date.now());
  const policy = useQuery({
    queryKey: ['policy', policyId, 'poll'],
    queryFn: () => policiesApi.get(policyId),
    refetchInterval: (q) =>
      q.state.data?.status === 'ACTIVE' || Date.now() - startedAt.current > 120_000 ? false : 2000,
  });
  const active = policy.data?.status === 'ACTIVE';
  useEffect(() => {
    if (active) {
      qc.invalidateQueries({ queryKey: ['policies'] });
      qc.invalidateQueries({ queryKey: ['policy', policyId], exact: true });
    }
  }, [active, qc, policyId]);

  return (
    <div className="space-y-4">
      {pending ? (
        <Notice tone="warning">Your payment is being processed by the (simulated) gateway. Check your payments page shortly.</Notice>
      ) : (
        <Notice tone="success">Payment successful{payment.last4 ? ` (${payment.brand ?? 'card'} •••• ${payment.last4})` : ''}.</Notice>
      )}
      <Card title="Policy activation">
        {active ? (
          <p className="text-sm">
            Your policy is now <StatusBadge status="ACTIVE" />
            {policy.data?.policy_number ? ` — ${policy.data.policy_number}` : ''}.{' '}
            <Link to={`/policies/${policyId}`} className="text-accent underline">
              View policy
            </Link>
          </p>
        ) : (
          <p role="status" className="text-sm text-fg-muted">
            Your policy will be activated in a few seconds… (current status: {policy.data?.status?.replace(/_/g, ' ') ?? 'checking'})
          </p>
        )}
      </Card>
      {payment.invoice_id && (
        <Card title="Invoice">
          <QueryState query={invoice}>
            {(inv) => (
              <>
                <DescriptionList
                  items={[
                    ['Invoice number', inv.invoice_number],
                    ['Issued', formatDate(inv.issued_at ?? inv.created_at)],
                    ['Subtotal', formatMoney(inv.subtotal)],
                    [`Tax${inv.tax_rate_bps ? ` (${inv.tax_rate_bps / 100}%)` : ''}`, formatMoney(inv.tax)],
                    ['Total', formatMoney(inv.total)],
                  ]}
                />
                {inv.line_items && inv.line_items.length > 0 && (
                  <TableWrap>
                    <table className="table mt-3">
                      <thead>
                        <tr>
                          <th scope="col">Item</th>
                          <th scope="col">Amount</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-white/[0.06]">
                        {inv.line_items.map((l, i) => (
                          <tr key={i}>
                            <td>{l.description}</td>
                            <td>{formatMoney(l.amount)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </TableWrap>
                )}
              </>
            )}
          </QueryState>
        </Card>
      )}
    </div>
  );
}
