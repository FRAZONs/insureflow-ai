import { useQuery } from '@tanstack/react-query';
import { policyTermsApi } from '../api/agent';
import { formatDate } from '../lib/dates';
import { Card } from './ui';

/** When this policy's claims can be made, from the approved policy wording in force at the start (FR-AI-15). */
export function ClaimTimingCard({ productCode, startDate }: { productCode: string; startDate: string }) {
  const timing = useQuery({
    queryKey: ['policy-terms', productCode, startDate],
    queryFn: () => policyTermsApi.claimTiming(productCode, startDate),
    staleTime: 60 * 60 * 1000,
  });
  const t = timing.data;
  if (!t) return null; // no waiting period in the wording, still loading, or unavailable: nothing to add
  const today = new Date().toISOString().slice(0, 10);
  return (
    <Card title="When you can claim">
      <ul className="space-y-1 text-sm text-fg-soft">
        <li>Accident claims: from {formatDate(t.accident_claims_from)} (day 1 of the policy).</li>
        <li>
          Illness claims: from {formatDate(t.illness_claims_from)} ({t.initial_waiting_days}-day waiting period)
          {t.illness_claims_from <= today ? ' – already open.' : '.'}
        </li>
      </ul>
      <p className="mt-2 text-xs text-fg-faint">
        From {t.source}. {t.note}
      </p>
    </Card>
  );
}
