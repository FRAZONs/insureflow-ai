import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ClaimReviewPanel } from '../components/ClaimReviewPanel';

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

const CLAIM = '11111111-1111-4111-8111-111111111111';

const review = {
  id: 'r1',
  claim_id: CLAIM,
  claim_number: 'CLM-2026-000001',
  status: 'COMPLETED',
  recommendation: 'ACCEPT',
  confidence: 'HIGH',
  summary: 'The hospital bill matches the claim.',
  suggested_amount: { amount: 4_200_000, currency: 'INR' },
  findings: [{ type: 'SUPPORTS', text: 'Bill total matches the claimed amount.', evidence: ['CLAIM', 'DOC-1'] }],
  rule_checks: [
    { id: 'COVERAGE_PERIOD', label: 'Incident within coverage period', status: 'PASS', detail: 'ok', blocking: false },
  ],
  extracted_figures: [{ document: 'DOC-1', label: 'Bill total', amount_rupees: 42000 }],
  missing_documents: [],
  documents: [{ ref: 'DOC-1', id: 'd1', document_type: 'MEDICAL_BILL', mime_type: 'application/pdf', read: true, skipped_reason: null }],
  sources: [],
  guard_notes: [],
  mode: 'ai',
  model: 'gpt-5-nano',
  trigger: 'claim.submitted',
  error_code: null,
  advisory: 'AI recommendation for the claims administrator. It is advisory only.',
  created_at: '2026-12-03T10:00:00Z',
};

function renderPanel() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <ClaimReviewPanel claimId={CLAIM} />
    </QueryClientProvider>,
  );
}

describe('AI claim review panel (FR-AI-13)', () => {
  const fetchMock = vi.fn();
  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal('fetch', fetchMock);
  });
  afterEach(() => vi.unstubAllGlobals());

  it('shows the advisory recommendation with its evidence and offers no decision buttons', async () => {
    fetchMock.mockImplementation(async () =>
      json(200, { claim_id: CLAIM, latest: review, history: [review], pending: null }),
    );
    renderPanel();
    expect(await screen.findByText('ACCEPT')).toBeInTheDocument();
    expect(screen.getByText(/advisory only/i)).toBeInTheDocument();
    expect(screen.getByText('Bill total matches the claimed amount.')).toBeInTheDocument();
    expect(screen.getByText('[CLAIM, DOC-1]')).toBeInTheDocument();
    expect(screen.getByText(/Figures read from documents/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /approve|reject/i })).not.toBeInTheDocument();
  });

  it('asks for a new review and shows it as queued', async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementation(async (_url: string, init?: RequestInit) =>
      init?.method === 'POST'
        ? json(202, {
            claim_id: CLAIM,
            latest: null,
            history: [],
            pending: { trigger: 'admin_rerun', due_at: '2026-12-03T10:00:00Z', attempts: 0, last_error: null },
          })
        : json(200, { claim_id: CLAIM, latest: null, history: [], pending: null }),
    );
    renderPanel();
    expect(await screen.findByText('No AI review yet.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Review again' }));
    await waitFor(() => expect(screen.getByText(/A review is queued/)).toBeInTheDocument());
    const post = fetchMock.mock.calls.find(([, init]) => init?.method === 'POST');
    expect(String(post?.[0])).toContain(`/api/agent/claim-reviews/${CLAIM}/rerun`);
  });

  it('says when the last review failed', async () => {
    fetchMock.mockImplementation(async () =>
      json(200, {
        claim_id: CLAIM,
        latest: { ...review, status: 'FAILED', recommendation: null, error_code: 'PROVIDER_ERROR' },
        history: [],
        pending: null,
      }),
    );
    renderPanel();
    expect(await screen.findByText(/The last AI review failed \(PROVIDER_ERROR\)/)).toBeInTheDocument();
  });
});
