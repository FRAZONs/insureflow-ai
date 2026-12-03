import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { KycReviewPanel } from '../components/KycReviewPanel';
import { ClaimTimingCard } from '../components/ClaimTimingCard';
import { ClaimInsightsPanel } from '../components/ClaimInsightsPanel';
import { idNumberIssue, phoneIssue, verhoeffValid } from '../lib/idPatterns';

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

function withClient(ui: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

describe('ID number patterns (FR-CUS-04)', () => {
  it('checks the Aadhaar Verhoeff digit and PAN holder type', () => {
    expect(verhoeffValid('234567890124')).toBe(true);
    expect(idNumberIssue('AADHAAR', '2345 6789 0124')).toBeNull();
    expect(idNumberIssue('AADHAAR', '2345 6789 0125')).toMatch(/check digit/);
    expect(idNumberIssue('AADHAAR', '1234 5678 9012')).toMatch(/12 digits/);
    expect(idNumberIssue('PAN', 'abcpe1234f')).toBeNull();
    expect(idNumberIssue('PAN', 'ABCDE1234F')).not.toBeNull(); // D is not a holder type
    expect(idNumberIssue('PASSPORT', 'K1234567')).toBeNull();
    expect(idNumberIssue('DRIVING_LICENSE', 'MH12 20110012345')).toBeNull();
  });

  it('accepts Indian mobiles and international numbers only', () => {
    expect(phoneIssue('+91 98765 43210')).toBeNull();
    expect(phoneIssue('+44 20 7946 0958')).toBeNull();
    expect(phoneIssue('12345')).not.toBeNull();
  });
});

describe('Admin AI panels and customer claim timing', () => {
  const fetchMock = vi.fn();
  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal('fetch', fetchMock);
  });
  afterEach(() => vi.unstubAllGlobals());

  it('KYC check shows what the AI compared and offers no decision buttons (FR-AI-16)', async () => {
    const latest = {
      id: 'k', customer_id: 'c1', status: 'COMPLETED', recommendation: 'VERIFY', confidence: 'HIGH',
      summary: 'The Aadhaar card matches the profile.', findings: [],
      rule_checks: [{ id: 'ID_DOCUMENT', label: 'Identity document uploaded', status: 'PASS', detail: '1', blocking: false }],
      documents: [{ ref: 'DOC-1', id: 'd', document_type: 'AADHAAR', mime_type: 'application/pdf', read: true, skipped_reason: null,
        seen: { type_seen: 'AADHAAR', name_match: 'YES', dob_match: 'YES', address_match: 'NOT_SHOWN', number_last4: '0124',
          expiry_date: null, edit_signs: [], legible: true } }],
      sources: [], guard_notes: [], mode: 'ai', model: 'gpt-5-nano', trigger: 'kyc.document_uploaded', error_code: null,
      advisory: 'AI check of the identity documents. It is advisory only.', created_at: '2026-12-03T10:00:00Z',
    };
    fetchMock.mockResolvedValue(json(200, { customer_id: 'c1', latest, history: [], pending: null }));
    withClient(<KycReviewPanel customerId="c1" />);
    expect(await screen.findByText('The Aadhaar card matches the profile.')).toBeInTheDocument();
    expect(screen.getByText('number ends 0124')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^verify$/i })).toBeNull();
    expect(screen.getByRole('button', { name: 'Check again' })).toBeInTheDocument();
  });

  it('policy page shows when accident and illness claims open (FR-AI-15)', async () => {
    fetchMock.mockResolvedValue(
      json(200, {
        product_code: 'HEALTH_GOLD', policy_start: '2026-12-01', initial_waiting_days: 30,
        accident_claims_from: '2026-12-01', illness_claims_from: '2026-12-31',
        source: 'Health Gold policy wording v2026.1', note: 'Pre-existing conditions have their own waiting period.',
      }),
    );
    withClient(<ClaimTimingCard productCode="HEALTH_GOLD" startDate="2026-12-01" />);
    expect(await screen.findByText('When you can claim')).toBeInTheDocument();
    expect(screen.getByText(/30-day waiting period/)).toBeInTheDocument();
    expect(String(fetchMock.mock.calls[0][0])).toContain('/api/agent/policy-terms?product_code=HEALTH_GOLD');
  });

  it('policy page shows nothing when the wording has no waiting period', async () => {
    fetchMock.mockResolvedValue(json(404, { error: { code: 'TERMS_NOT_FOUND', message: 'none', details: [] } }));
    const { container } = withClient(<ClaimTimingCard productCode="MOTOR_CAR" startDate="2026-12-01" />);
    await new Promise((r) => setTimeout(r, 20));
    expect(container).toBeEmptyDOMElement();
  });

  it('claim insights list the risk signals with the not-a-verdict note (FR-CLM-10)', async () => {
    fetchMock.mockResolvedValue(
      json(200, {
        claim_id: 'c', note: 'Signals are prompts to look closer, not a verdict.', text_flags: [],
        timeline: { policy_start: '2026-11-20', policy_end: '2027-11-19', incident_date: '2026-11-25', policy_day_of_incident: 6,
          days_incident_to_submission: 2, claims_on_policy: 1, approved_on_policy: 0 },
        signals: [{ code: 'EARLY_CLAIM', label: 'Early claim', detail: 'Incident on day 6 of the policy.', severity: 'WARN' }],
      }),
    );
    withClient(<ClaimInsightsPanel claimId="c" />);
    expect(await screen.findByText('Early claim:')).toBeInTheDocument();
    expect(screen.getByText('Signals are prompts to look closer, not a verdict.')).toBeInTheDocument();
  });
});
