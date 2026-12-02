import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { claimsApi, paymentsApi, policiesApi } from '../../api/endpoints';
import { useUser } from '../../auth/AuthContext';
import { AnimatedNumber, Stagger, StaggerItem } from '../../components/fx/motion';
import { Card, Notice, PageHeader, StatusBadge } from '../../components/ui';
import { Icon, type IconName } from '../../components/ui/Icon';
import { QueryState } from '../../components/ui/QueryState';
import { useMyCustomer } from '../../hooks/useCustomer';
import { formatDate } from '../../lib/dates';
import { formatMoney } from '../../lib/money';

function greeting(): string {
  const h = new Date().getHours();
  if (h < 5) return 'Working late';
  if (h < 12) return 'Good morning';
  if (h < 18) return 'Good afternoon';
  return 'Good evening';
}

function StatTile({
  to,
  icon,
  label,
  value,
  loading,
  tint,
}: {
  to: string;
  icon: IconName;
  label: string;
  value: number | undefined;
  loading: boolean;
  tint: string;
}) {
  return (
    <Link to={to} className="card card-lift group block">
      <div className="relative flex items-center justify-between">
        <div>
          <p className="text-xs font-medium uppercase tracking-wider text-fg-muted">{label}</p>
          <p className="mt-2 font-display text-4xl font-semibold tracking-tight text-fg">
            {loading || value === undefined ? <span className="skeleton inline-block h-9 w-12 align-middle" /> : <AnimatedNumber value={value} />}
          </p>
        </div>
        <span className={`grid h-12 w-12 place-items-center rounded-2xl bg-gradient-to-br ${tint} text-white shadow-lg transition-transform duration-300 group-hover:scale-110 group-hover:-rotate-3`}>
          <Icon name={icon} className="h-6 w-6" />
        </span>
      </div>
    </Link>
  );
}

function ActionTile({ to, icon, title, text, primary }: { to: string; icon: IconName; title: string; text: string; primary?: boolean }) {
  return (
    <Link
      to={to}
      className={`group relative flex items-center gap-4 overflow-hidden rounded-2xl border p-5 transition duration-300 hover:-translate-y-0.5 ${
        primary
          ? 'border-indigo-300/30 bg-gradient-to-br from-indigo-500 via-indigo-600 to-violet-600 text-white shadow-glow hover:shadow-glow-lg'
          : 'border-white/10 bg-white/[0.04] text-fg hover:border-white/20 hover:bg-white/[0.07]'
      }`}
    >
      {primary && <span className="absolute -right-10 -top-12 h-40 w-40 rounded-full" style={{ background: 'radial-gradient(closest-side, rgba(255,255,255,.28), rgba(255,255,255,0))' }} />}
      <span className={`relative grid h-12 w-12 shrink-0 place-items-center rounded-xl ${primary ? 'bg-white/20' : 'bg-white/[0.07] text-accent'}`}>
        <Icon name={icon} className="h-6 w-6" />
      </span>
      <span className="relative min-w-0">
        <span className="block font-medium">{title}</span>
        <span className={`block text-sm ${primary ? 'text-white/75' : 'text-fg-muted'}`}>{text}</span>
      </span>
      <Icon name="arrow" className="relative ml-auto h-5 w-5 shrink-0 transition-transform duration-300 group-hover:translate-x-1" />
    </Link>
  );
}

export function DashboardPage() {
  const user = useUser();
  const customer = useMyCustomer();
  const policies = useQuery({ queryKey: ['policies', 'mine'], queryFn: () => policiesApi.list({ per_page: 5 }) });
  const claims = useQuery({
    queryKey: ['claims', 'customer', user.id, 1],
    queryFn: () => claimsApi.listForCustomer(user.id, { per_page: 5 }),
  });
  const payments = useQuery({
    queryKey: ['payments', 'customer', user.id, 1],
    queryFn: () => paymentsApi.listForCustomer(user.id, { per_page: 5 }),
  });

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Overview"
        title={`${greeting()}, ${user.full_name.split(' ')[0]}`}
        subtitle="Your insurance at a glance."
      />

      {customer.data === null && (
        <Notice tone="warning">
          You have not completed your profile yet. <Link to="/profile" className="font-medium underline">Complete it now</Link> to buy a policy.
        </Notice>
      )}
      {customer.data && customer.data.kyc_status !== 'VERIFIED' && (
        <Notice tone="info">
          KYC status: <StatusBadge status={customer.data.kyc_status} />. A verified KYC is needed to apply for a policy.{' '}
          <Link to="/profile" className="font-medium underline">Manage KYC</Link>
        </Notice>
      )}

      <Stagger className="grid gap-4 sm:grid-cols-3">
        <StaggerItem>
          <StatTile to="/policies" icon="policies" label="Policies" value={policies.data?.total} loading={policies.isLoading} tint="from-indigo-500 to-violet-500" />
        </StaggerItem>
        <StaggerItem>
          <StatTile to="/claims" icon="claims" label="Claims" value={claims.data?.total} loading={claims.isLoading} tint="from-sky-500 to-cyan-500" />
        </StaggerItem>
        <StaggerItem>
          <StatTile to="/payments" icon="payments" label="Payments" value={payments.data?.total} loading={payments.isLoading} tint="from-emerald-500 to-teal-500" />
        </StaggerItem>
      </Stagger>

      <Stagger className="grid gap-4 md:grid-cols-2">
        <StaggerItem>
          <ActionTile primary to="/quotes" icon="sparkle" title="Get a quote" text="See your premium in seconds" />
        </StaggerItem>
        <StaggerItem>
          <ActionTile to="/claims/new" icon="claims" title="File a claim" text="Track it from submission to payout" />
        </StaggerItem>
      </Stagger>

      <Stagger className="grid gap-4 xl:grid-cols-3">
        <StaggerItem>
          <Card className="h-full" title={<Link to="/policies" className="hover:text-accent">My policies</Link>}>
            <QueryState query={policies} isEmpty={(d) => d.items.length === 0} empty="No policies yet.">
              {(d) => (
                <ul className="divide-y divide-white/[0.06] text-sm">
                  {d.items.map((p) => (
                    <li key={p.id} className="flex items-center justify-between gap-2 py-2.5">
                      <Link to={`/policies/${p.id}`} className="min-w-0 truncate text-accent hover:underline">
                        {p.policy_number ?? p.product_code}
                      </Link>
                      <StatusBadge status={p.status} />
                    </li>
                  ))}
                </ul>
              )}
            </QueryState>
          </Card>
        </StaggerItem>
        <StaggerItem>
          <Card className="h-full" title={<Link to="/claims" className="hover:text-accent">My claims</Link>}>
            <QueryState query={claims} isEmpty={(d) => d.items.length === 0} empty="No claims filed.">
              {(d) => (
                <ul className="divide-y divide-white/[0.06] text-sm">
                  {d.items.map((c) => (
                    <li key={c.id} className="flex items-center justify-between gap-2 py-2.5">
                      <Link to={`/claims/${c.id}`} className="min-w-0 truncate text-accent hover:underline">
                        {c.claim_number}
                      </Link>
                      <StatusBadge status={c.status} />
                    </li>
                  ))}
                </ul>
              )}
            </QueryState>
          </Card>
        </StaggerItem>
        <StaggerItem>
          <Card className="h-full" title={<Link to="/payments" className="hover:text-accent">Recent payments</Link>}>
            <QueryState query={payments} isEmpty={(d) => d.items.length === 0} empty="No payments yet.">
              {(d) => (
                <ul className="divide-y divide-white/[0.06] text-sm">
                  {d.items.map((p) => (
                    <li key={p.id} className="flex items-center justify-between gap-2 py-2.5">
                      <span className="min-w-0">
                        <span className="block truncate text-fg">{formatMoney(p.amount)}</span>
                        <span className="block text-xs text-fg-muted">{formatDate(p.paid_at ?? p.created_at)}</span>
                      </span>
                      <StatusBadge status={p.status} />
                    </li>
                  ))}
                </ul>
              )}
            </QueryState>
          </Card>
        </StaggerItem>
      </Stagger>
    </div>
  );
}
