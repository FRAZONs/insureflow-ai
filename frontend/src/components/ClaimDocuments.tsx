import { useState } from 'react';
import { openAuthenticatedFile } from '../api/client';
import { claimsApi } from '../api/endpoints';
import type { Claim } from '../api/types';
import { formatDate } from '../lib/dates';
import { Button } from './ui';
import { ErrorMessage } from './ui/QueryState';

const TYPE_LABELS: Record<string, string> = {
  MEDICAL_BILL: 'Medical bill',
  DISCHARGE_SUMMARY: 'Discharge summary',
  PRESCRIPTION: 'Prescription',
  POLICE_REPORT: 'Police report',
  PHOTO: 'Photo',
  INVOICE: 'Invoice',
  OTHER: 'Other',
};

function label(type?: string | null): string {
  if (!type) return 'Document';
  return TYPE_LABELS[type] ?? type.replace(/_/g, ' ').toLowerCase().replace(/^\w/, (ch) => ch.toUpperCase());
}

function size(bytes?: number): string {
  if (!bytes) return '';
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** Supporting documents of a claim with a View button (FR-CLM-06). The file opens through the authorized API. */
export function ClaimDocuments({ claim }: { claim: Claim }) {
  const [error, setError] = useState<unknown>(null);
  const docs = claim.documents ?? [];
  if (docs.length === 0) return <p className="text-sm text-fg-muted">No supporting documents uploaded.</p>;
  return (
    <div>
      <ErrorMessage error={error} />
      <ul className="divide-y divide-white/[0.06] text-sm">
        {docs.map((d, i) => (
          <li key={d.id} className="flex items-center justify-between gap-2 py-2">
            <span>
              <span className="mr-2 font-mono text-xs text-fg-muted">DOC-{i + 1}</span>
              {label(d.document_type)}
              <span className="text-fg-muted">
                {' '}
                · {d.mime_type === 'application/pdf' ? 'PDF' : 'Image'}
                {d.size_bytes ? ` · ${size(d.size_bytes)}` : ''} · {formatDate(d.created_at)}
              </span>
            </span>
            <Button
              variant="ghost"
              aria-label={`View ${label(d.document_type)} DOC-${i + 1}`}
              onClick={() => {
                setError(null);
                openAuthenticatedFile(claimsApi.documentPath(claim.id, d.id)).catch(setError);
              }}
            >
              View
            </Button>
          </li>
        ))}
      </ul>
    </div>
  );
}
