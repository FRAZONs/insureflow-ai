import { useQueries } from '@tanstack/react-query';
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { adminApi, STAT_AREAS, type StatArea } from '../../api/endpoints';
import type { Stats } from '../../api/types';
import { AnimatedNumber, Stagger, StaggerItem } from '../../components/fx/motion';
import { Card, PageHeader } from '../../components/ui';
import { ErrorMessage, Spinner } from '../../components/ui/QueryState';
import { formatMoney, formatNumber } from '../../lib/money';

const AREA_LABELS: Record<StatArea, string> = {
  identity: 'Users',
  customers: 'Customers',
  policies: 'Policies',
  quotes: 'Quotes',
  claims: 'Claims',
  billing: 'Billing',
};

const SERIES_COLOR = '#818cf8';
const GRID_COLOR = 'rgba(255,255,255,0.07)';
const AXIS_COLOR = '#94a0c0';
const TOOLTIP_STYLE = {
  background: 'rgba(15,20,36,0.96)',
  border: '1px solid rgba(255,255,255,0.12)',
  borderRadius: 12,
  color: '#eef1fb',
  boxShadow: '0 12px 40px -12px rgba(0,0,0,0.7)',
};

function isMoney(v: unknown): v is { amount: number; currency: string } {
  return typeof v === 'object' && v !== null && typeof (v as { amount?: unknown }).amount === 'number' && 'currency' in v;
}

function humanize(key: string): string {
  const s = key.replace(/_/g, ' ');
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** Top-level scalar KPIs (numbers and Money) of a stats object. Shapes are service-defined, so we render what is there. */
interface Kpi {
  label: string;
  value: number;
  money: boolean;
}

function kpis(stats: Stats): Kpi[] {
  const out: Kpi[] = [];
  for (const [k, v] of Object.entries(stats)) {
    if (typeof v === 'number') out.push({ label: humanize(k), value: v, money: k.endsWith('_paise') });
    else if (isMoney(v)) out.push({ label: humanize(k), value: v.amount, money: true });
  }
  return out;
}

interface BarSeries {
  title: string;
  data: { name: string; value: number }[];
}
interface TrendSeries {
  title: string;
  money: boolean;
  data: { name: string; value: number }[];
}

/** Objects of numbers (e.g. by_status, by_role) become bar charts. */
function barSeries(area: StatArea, stats: Stats): BarSeries[] {
  const out: BarSeries[] = [];
  for (const [k, v] of Object.entries(stats)) {
    if (v && typeof v === 'object' && !Array.isArray(v) && !isMoney(v)) {
      const entries = Object.entries(v as Record<string, unknown>).filter(([, n]) => typeof n === 'number') as [string, number][];
      if (entries.length > 0) {
        out.push({
          title: `${AREA_LABELS[area]}: ${humanize(k).toLowerCase()}`,
          data: entries.map(([name, value]) => ({ name: name.replace(/_/g, ' '), value })),
        });
      }
    }
  }
  return out;
}

/** Arrays of {label, number|Money} (e.g. a 12-month revenue trend) become line charts. */
function trendSeries(area: StatArea, stats: Stats): TrendSeries[] {
  const out: TrendSeries[] = [];
  for (const [k, v] of Object.entries(stats)) {
    if (!Array.isArray(v) || v.length === 0 || typeof v[0] !== 'object' || v[0] === null) continue;
    const sample = v[0] as Record<string, unknown>;
    const labelKey = Object.keys(sample).find((x) => typeof sample[x] === 'string');
    const valueKey = Object.keys(sample).find((x) => typeof sample[x] === 'number' || isMoney(sample[x]));
    if (!labelKey || !valueKey) continue;
    const money = isMoney(sample[valueKey]);
    out.push({
      title: `${AREA_LABELS[area]}: ${humanize(k).toLowerCase()}`,
      money,
      data: (v as Record<string, unknown>[]).map((row) => {
        const raw = row[valueKey];
        return { name: String(row[labelKey]), value: isMoney(raw) ? raw.amount : Number(raw) };
      }),
    });
  }
  return out;
}

export function AdminDashboardPage() {
  const results = useQueries({
    queries: STAT_AREAS.map((area) => ({
      queryKey: ['admin', 'stats', area],
      queryFn: () => adminApi.stats(area),
      retry: 1,
    })),
  });

  const loaded = STAT_AREAS.map((area, i) => ({ area, data: results[i].data })).filter(
    (r): r is { area: StatArea; data: Stats } => Boolean(r.data),
  );
  const bars = loaded.flatMap((r) => barSeries(r.area, r.data)).slice(0, 4);
  const trends = loaded.flatMap((r) => trendSeries(r.area, r.data)).slice(0, 2);

  return (
    <div className="space-y-4">
      <PageHeader eyebrow="Operations" title="Admin dashboard" subtitle="Key figures from each service. A failing service shows an error tile." />
      <Stagger className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {STAT_AREAS.map((area, i) => {
          const q = results[i];
          return (
            <StaggerItem key={area}>
            <Card className="h-full" lift title={AREA_LABELS[area]}>
              {q.isLoading ? (
                <Spinner />
              ) : q.error ? (
                <ErrorMessage error={q.error} title="Stats unavailable" />
              ) : q.data && kpis(q.data).length > 0 ? (
                <dl className="grid grid-cols-2 gap-x-4 gap-y-5">
                  {kpis(q.data).map(({ label, value, money }) => (
                    <div key={label}>
                      <dt className="text-xs uppercase tracking-wider text-fg-muted">{label}</dt>
                      <dd className="mt-1 font-display text-2xl font-semibold tracking-tight text-fg">
                        <AnimatedNumber value={value} money={money} />
                      </dd>
                    </div>
                  ))}
                </dl>
              ) : (
                <p className="text-sm text-fg-muted">No figures reported.</p>
              )}
            </Card>
            </StaggerItem>
          );
        })}
      </Stagger>

      {(trends.length > 0 || bars.length > 0) && (
        <div className="grid gap-4 xl:grid-cols-2">
          {trends.map((t) => (
            <Card key={t.title} title={t.title}>
              <div className="h-64" role="img" aria-label={`Line chart: ${t.title}`}>
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={t.data} margin={{ top: 8, right: 16, bottom: 0, left: 8 }}>
                    <CartesianGrid stroke={GRID_COLOR} vertical={false} />
                    <XAxis dataKey="name" tick={{ fontSize: 12, fill: AXIS_COLOR }} stroke={GRID_COLOR} />
                    <YAxis
                      tick={{ fontSize: 12, fill: AXIS_COLOR }}
                      stroke={GRID_COLOR}
                      width={t.money ? 90 : 48}
                      tickFormatter={(v: number) => (t.money ? formatMoney(v).replace(/\.00$/, '') : formatNumber(v))}
                    />
                    <Tooltip contentStyle={TOOLTIP_STYLE} cursor={{ stroke: 'rgba(255,255,255,0.15)' }} formatter={(v: number) => [t.money ? formatMoney(v) : formatNumber(v), 'Value']} />
                    <Line type="monotone" dataKey="value" stroke={SERIES_COLOR} strokeWidth={2.5} dot={{ r: 3.5, fill: SERIES_COLOR, strokeWidth: 0 }} activeDot={{ r: 6, fill: '#67e8f9', strokeWidth: 0 }} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </Card>
          ))}
          {bars.map((b) => (
            <Card key={b.title} title={b.title}>
              <div className="h-64" role="img" aria-label={`Bar chart: ${b.title}`}>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={b.data} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
                    <defs>
                      <linearGradient id="bar-grad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor="#a5b4fc" />
                        <stop offset="100%" stopColor="#6366f1" stopOpacity={0.55} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid stroke={GRID_COLOR} vertical={false} />
                    <XAxis dataKey="name" tick={{ fontSize: 12, fill: AXIS_COLOR }} stroke={GRID_COLOR} interval={0} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 12, fill: AXIS_COLOR }} stroke={GRID_COLOR} width={40} />
                    <Tooltip contentStyle={TOOLTIP_STYLE} cursor={{ fill: 'rgba(255,255,255,0.04)' }} formatter={(v: number) => [formatNumber(v), 'Count']} />
                    <Bar dataKey="value" fill="url(#bar-grad)" radius={[8, 8, 0, 0]} maxBarSize={48} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
