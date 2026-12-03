import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ClaimDocuments } from '../components/ClaimDocuments';
import type { Claim } from '../api/types';

const claim = {
  id: 'c1',
  claim_number: 'CLM-2026-000001',
  documents: [
    { id: 'd1', document_type: 'MEDICAL_BILL', mime_type: 'application/pdf', size_bytes: 2048, created_at: '2026-12-03T10:00:00Z' },
    { id: 'd2', document_type: 'PHOTO', mime_type: 'image/png', size_bytes: 4096, created_at: '2026-12-03T10:01:00Z' },
  ],
} as unknown as Claim;

describe('Claim documents (FR-CLM-06)', () => {
  const fetchMock = vi.fn();
  const openMock = vi.fn();
  beforeEach(() => {
    fetchMock.mockReset();
    openMock.mockReset();
    vi.stubGlobal('fetch', fetchMock);
    vi.stubGlobal('open', openMock);
    URL.createObjectURL = vi.fn(() => 'blob:doc');
    URL.revokeObjectURL = vi.fn();
  });
  afterEach(() => vi.unstubAllGlobals());

  it('lists each document with the same DOC-n reference as the AI review and opens it through the API', async () => {
    const user = userEvent.setup();
    fetchMock.mockResolvedValue(new Response(new Blob(['%PDF-1.4']), { status: 200 }));
    render(<ClaimDocuments claim={claim} />);
    expect(screen.getByText('DOC-1')).toBeInTheDocument();
    expect(screen.getByText('Medical bill')).toBeInTheDocument();
    expect(screen.getByText('Photo')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'View Medical bill DOC-1' }));
    await waitFor(() => expect(openMock).toHaveBeenCalledWith('blob:doc', '_blank', 'noopener'));
    expect(String(fetchMock.mock.calls[0][0])).toContain('/api/claims/c1/documents/d1');
  });

  it('says when there are no documents', () => {
    render(<ClaimDocuments claim={{ ...claim, documents: [] } as Claim} />);
    expect(screen.getByText('No supporting documents uploaded.')).toBeInTheDocument();
  });
});
