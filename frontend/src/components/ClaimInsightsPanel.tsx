import { useQuery } from '@tanstack/react-query';
import { claimsApi } from '../api/endpoints';
import { formatDate } from '../lib/dates';
import { formatMoney } from '../lib/money';
import { DescriptionList, Notice } from './ui';
import { QueryState } from './ui/QueryState';

/**
 * The claim against the policy's history (FR-CLM-10), for the admin only. Signals are prompts to look closer,
 * never a verdict, and they are not shown to the AI reviewer.
 */
export function ClaimInsightsPanel({ claimId }: { claimId: string }) {
  const insights = useQuery({ queryKey: ['claim-insights', claimId], queryFn: () => claimsApi.insights(claimId) });
  return (
    <QueryState query={insights}>
      {(i) => (
        <div className="space-y-3">
          <DescriptionList
            items={[
              ['Policy period', i.timeline.policy_start ? `${formatDate(i.timeline.policy_start)} → ${formatDate(i.timeline.policy_end)}` : '—'],
              ['Incident on policy day', i.timeline.policy_day_of_incident ?? '—'],
              ['Reported after incident', `${i.timeline.days_incident_to_submission} day(s)`],
              ['Claims on this policy', i.timeline.claims_on_policy],
              ['Already approved on this policy', formatMoney({ amount: i.timeline.approved_on_policy, currency: 'INR' })],
            ]}
          />
          {i.signals.length === 0 ? (
            <p className="text-sm text-fg-muted">No risk signals.</p>
          ) : (
            <ul className="space-y-1 text-sm" aria-label="Risk signals">
              {i.signals.map((s) => (
                <li key={s.code}>
                  <span className={`font-mono text-xs ${s.severity === 'WARN' ? 'text-amber-300' : 'text-fg-muted'}`}>
                    {s.severity}
                  </span>{' '}
                  <span className="text-fg-soft">{s.label}:</span> <span className="text-fg-muted">{s.detail}</span>
                </li>
              ))}
            </ul>
          )}
          <Notice tone="info">{i.note}</Notice>
        </div>
      )}
    </QueryState>
  );
}
