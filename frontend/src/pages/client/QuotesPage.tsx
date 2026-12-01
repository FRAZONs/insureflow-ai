import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { policiesApi, productsApi, quotesApi } from '../../api/endpoints';
import type { Quote } from '../../api/types';
import { useUser } from '../../auth/AuthContext';
import { Button, Card, Field, Notice, PageHeader, Pager, StatusBadge, TableWrap } from '../../components/ui';
import { ErrorMessage, QueryState } from '../../components/ui/QueryState';
import { useMyCustomer } from '../../hooks/useCustomer';
import { AnimatedNumber } from '../../components/fx/motion';
import { formatDate } from '../../lib/dates';
import { formatMoney, paiseToRupees, toMoney } from '../../lib/money';

// Assumed region codes for TRAVEL (not fixed by the contracts; quote-service validates).
const REGIONS = [
  ['ASIA', 'Asia'],
  ['EUROPE', 'Europe'],
  ['AMERICAS', 'Americas'],
  ['WORLDWIDE', 'Worldwide'],
] as const;

const DISCLAIMER = 'Demonstration pricing. Not an actuarial quotation.';

export function QuotesPage() {
  const [result, setResult] = useState<Quote | null>(null);
  return (
    <div className="space-y-4">
      <PageHeader title="Quotes" subtitle="Get an instant premium estimate. Quotes are valid for 30 days." />
      <div className="grid gap-4 xl:grid-cols-2">
        <QuoteForm onQuoted={setResult} />
        {result ? <QuoteResult quote={result} onChange={setResult} /> : (
          <Card title="Your quote">
            <p className="text-sm text-fg-muted">Fill in the form to see your premium, breakdown and underwriting decision.</p>
          </Card>
        )}
      </div>
      <MyQuotes onSelect={setResult} />
    </div>
  );
}

function QuoteForm({ onQuoted }: { onQuoted: (q: Quote) => void }) {
  const [params] = useSearchParams();
  const products = useQuery({ queryKey: ['products', ''], queryFn: () => productsApi.list() });
  const customer = useMyCustomer();
  const qc = useQueryClient();

  const [code, setCode] = useState(params.get('product') ?? '');
  const [sumInsured, setSumInsured] = useState('');
  const [term, setTerm] = useState('');
  const [smoker, setSmoker] = useState(false);
  const [vehicleAge, setVehicleAge] = useState('');
  const [tripDays, setTripDays] = useState('');
  const [region, setRegion] = useState('ASIA');
  const [formError, setFormError] = useState<string | null>(null);

  const product = useMemo(() => products.data?.items.find((p) => p.code === code), [products.data, code]);

  useEffect(() => {
    if (customer.data) setSmoker(customer.data.smoker);
  }, [customer.data]);

  useEffect(() => {
    if (product) {
      setTerm(String(product.term_options_years[0] ?? ''));
      setSumInsured((s) => s || String(paiseToRupees(product.min_sum_insured.amount)));
    }
  }, [product]);

  const create = useMutation({
    mutationFn: quotesApi.create,
    onSuccess: (q) => {
      onQuoted(q);
      qc.invalidateQueries({ queryKey: ['quotes'] });
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setFormError(null);
    if (!product) return setFormError('Select a product.');
    const rupees = Number(sumInsured);
    if (!Number.isFinite(rupees) || rupees <= 0) return setFormError('Enter a valid sum insured.');
    const si = toMoney(rupees);
    if (si.amount < product.min_sum_insured.amount || si.amount > product.max_sum_insured.amount) {
      return setFormError(
        `Sum insured must be between ${formatMoney(product.min_sum_insured)} and ${formatMoney(product.max_sum_insured)}.`,
      );
    }
    const risk: Record<string, unknown> = { smoker };
    if (product.line === 'MOTOR') {
      const age = Number(vehicleAge);
      if (!Number.isInteger(age) || age < 0 || age > 30) return setFormError('Vehicle age must be 0–30 years.');
      risk.vehicle_age_years = age;
    }
    if (product.line === 'TRAVEL') {
      const days = Number(tripDays);
      if (!Number.isInteger(days) || days < 1 || days > 365) return setFormError('Trip length must be 1–365 days.');
      risk.trip_days = days;
      risk.destination_region = region;
    }
    create.mutate({ product_code: product.code, sum_insured: si, term_years: Number(term), risk_inputs: risk });
  };

  return (
    <Card title="New quote">
      <QueryState query={products} isEmpty={(d) => d.items.length === 0} empty="No products available.">
        {(d) => (
          <form onSubmit={submit} noValidate className="space-y-3">
            {formError && (
              <p role="alert" className="text-sm text-rose-300">
                {formError}
              </p>
            )}
            <ErrorMessage error={create.error} />
            <Field id="product" label="Product">
              <select id="product" className="input" value={code} onChange={(e) => setCode(e.target.value)}>
                <option value="">Select a product…</option>
                {d.items.map((p) => (
                  <option key={p.code} value={p.code}>
                    {p.line} · {p.name}
                  </option>
                ))}
              </select>
            </Field>
            {product && (
              <>
                <Field
                  id="sum_insured"
                  label="Sum insured (₹)"
                  hint={`Between ${formatMoney(product.min_sum_insured)} and ${formatMoney(product.max_sum_insured)}`}
                >
                  <input
                    id="sum_insured"
                    type="number"
                    min={0}
                    step={1000}
                    className="input"
                    value={sumInsured}
                    onChange={(e) => setSumInsured(e.target.value)}
                  />
                </Field>
                <Field id="term" label="Term (years)">
                  <select id="term" className="input" value={term} onChange={(e) => setTerm(e.target.value)}>
                    {product.term_options_years.map((t) => (
                      <option key={t} value={t}>
                        {t} year{t > 1 ? 's' : ''}
                      </option>
                    ))}
                  </select>
                </Field>
                <div className="flex items-center gap-2">
                  <input id="q_smoker" type="checkbox" className="h-4 w-4" checked={smoker} onChange={(e) => setSmoker(e.target.checked)} />
                  <label htmlFor="q_smoker" className="text-sm text-fg-soft">
                    Smoker / tobacco user
                  </label>
                </div>
                {product.line === 'MOTOR' && (
                  <Field id="vehicle_age" label="Vehicle age (years)">
                    <input id="vehicle_age" type="number" min={0} max={30} className="input" value={vehicleAge} onChange={(e) => setVehicleAge(e.target.value)} />
                  </Field>
                )}
                {product.line === 'TRAVEL' && (
                  <>
                    <Field id="trip_days" label="Trip length (days)">
                      <input id="trip_days" type="number" min={1} max={365} className="input" value={tripDays} onChange={(e) => setTripDays(e.target.value)} />
                    </Field>
                    <Field id="region" label="Destination region">
                      <select id="region" className="input" value={region} onChange={(e) => setRegion(e.target.value)}>
                        {REGIONS.map(([v, l]) => (
                          <option key={v} value={v}>
                            {l}
                          </option>
                        ))}
                      </select>
                    </Field>
                  </>
                )}
              </>
            )}
            <Button type="submit" loading={create.isPending} disabled={!product}>
              Get quote
            </Button>
          </form>
        )}
      </QueryState>
    </Card>
  );
}

/** Accept / Apply actions for a quote. Apply needs KYC VERIFIED (server returns KYC_NOT_VERIFIED otherwise). */
function QuoteActions({ quote, onChange }: { quote: Quote; onChange?: (q: Quote) => void }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const accept = useMutation({
    mutationFn: () => quotesApi.accept(quote.id),
    onSuccess: (q) => {
      onChange?.(q ?? { ...quote, status: 'ACCEPTED' });
      qc.invalidateQueries({ queryKey: ['quotes'] });
    },
  });
  const apply = useMutation({
    mutationFn: () => policiesApi.apply(quote.id),
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: ['quotes'] });
      qc.invalidateQueries({ queryKey: ['policies'] });
      navigate(`/policies/${p.id}`);
    },
  });
  return (
    <div className="space-y-2">
      <ErrorMessage error={accept.error ?? apply.error} />
      <div className="flex flex-wrap gap-2">
        {quote.status === 'OPEN' && quote.decision !== 'DECLINE' && (
          <Button onClick={() => accept.mutate()} loading={accept.isPending}>
            Accept quote
          </Button>
        )}
        {quote.status === 'ACCEPTED' && (
          <Button onClick={() => apply.mutate()} loading={apply.isPending}>
            Apply for policy
          </Button>
        )}
      </div>
    </div>
  );
}

function QuoteResult({ quote, onChange }: { quote: Quote; onChange: (q: Quote) => void }) {
  return (
    <Card title="Your quote">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <p className="text-sm text-fg-muted">
            {quote.product_code} · {formatMoney(quote.sum_insured)} cover · {quote.term_years} yr
          </p>
          <p className="my-1 font-display text-5xl font-semibold tracking-tight">
            <span className="gradient-text-gold">
              <AnimatedNumber value={quote.premium.amount} money />
            </span>
          </p>
          <p className="text-xs text-fg-muted">Valid until {formatDate(quote.valid_until)}</p>
        </div>
        <div className="space-x-1 text-right">
          <StatusBadge status={quote.decision} /> <StatusBadge status={quote.status} />
        </div>
      </div>
      {quote.decision === 'REFER' && (
        <Notice tone="warning">This quote needs an underwriter review. You can still apply; an admin will review your application.</Notice>
      )}
      {quote.decision === 'DECLINE' && <Notice tone="warning">We cannot offer cover for these inputs.</Notice>}
      {quote.decision_reasons?.length > 0 && (
        <div className="mt-2 text-sm">
          <span className="font-medium">Reasons: </span>
          {quote.decision_reasons.map((r) => r.replace(/_/g, ' ').toLowerCase()).join('; ')}
        </div>
      )}
      {quote.breakdown?.length > 0 && (
        <TableWrap>
          <table className="table mt-3">
            <thead>
              <tr>
                <th scope="col">Factor</th>
                <th scope="col">Value</th>
                <th scope="col">Effect</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.06]">
              {quote.breakdown.map((b) => (
                <tr key={b.factor}>
                  <td>{b.label || b.factor}</td>
                  <td>{b.value}</td>
                  <td>{b.effect}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableWrap>
      )}
      <p className="my-3 text-xs italic text-fg-muted">{quote.disclaimer ?? DISCLAIMER}</p>
      <QuoteActions quote={quote} onChange={onChange} />
    </Card>
  );
}

function MyQuotes({ onSelect }: { onSelect: (q: Quote) => void }) {
  const user = useUser();
  const [page, setPage] = useState(1);
  const quotes = useQuery({
    queryKey: ['quotes', 'customer', user.id, page],
    queryFn: () => quotesApi.listForCustomer(user.id, { page, per_page: 10, sort: '-created_at' }),
  });
  return (
    <Card title="My quotes">
      <QueryState query={quotes} isEmpty={(d) => d.items.length === 0} empty="You have no quotes yet.">
        {(d) => (
          <>
            <TableWrap>
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">Product</th>
                    <th scope="col">Cover</th>
                    <th scope="col">Premium</th>
                    <th scope="col">Decision</th>
                    <th scope="col">Status</th>
                    <th scope="col">Valid until</th>
                    <th scope="col">
                      <span className="sr-only">Actions</span>
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.06]">
                  {d.items.map((q) => (
                    <tr key={q.id}>
                      <td>{q.product_code}</td>
                      <td>{formatMoney(q.sum_insured)}</td>
                      <td>{formatMoney(q.premium)}</td>
                      <td>
                        <StatusBadge status={q.decision} />
                      </td>
                      <td>
                        <StatusBadge status={q.status} />
                      </td>
                      <td>{formatDate(q.valid_until)}</td>
                      <td>
                        <Button variant="ghost" onClick={() => { onSelect(q); window.scrollTo({ top: 0, behavior: 'smooth' }); }}>
                          View
                        </Button>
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
  );
}
