import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { ApiError } from '../../api/client';
import { Icon } from './Icon';

/** Loading placeholder: a few shimmering rows instead of a bare spinner. */
export function Spinner({ label = 'Loading…' }: { label?: string }) {
  return (
    <div role="status" aria-label={label} className="space-y-3 py-2">
      <div className="skeleton h-4 w-2/3" />
      <div className="skeleton h-4 w-full" />
      <div className="skeleton h-4 w-5/6" />
      <span className="sr-only">{label}</span>
    </div>
  );
}

/** Extra guidance for error codes the user can act on. */
function hintFor(code: string): ReactNode {
  switch (code) {
    case 'KYC_NOT_VERIFIED':
      return (
        <>
          Your KYC must be verified first. <Link className="underline" to="/profile">Go to your profile</Link>.
        </>
      );
    case 'PROFILE_NOT_FOUND':
    case 'CUSTOMER_NOT_FOUND':
      return (
        <>
          Please <Link className="underline" to="/profile">complete your profile</Link> first.
        </>
      );
    default:
      return null;
  }
}

export function ErrorMessage({ error, title }: { error: unknown; title?: string }) {
  if (!error) return null;
  const apiErr = error instanceof ApiError ? error : null;
  const message = apiErr?.message ?? (error instanceof Error ? error.message : 'Something went wrong.');
  const hint = apiErr ? hintFor(apiErr.code) : null;
  return (
    <div
      role="alert"
      className="relative overflow-hidden rounded-xl border border-rose-400/25 bg-rose-400/[0.08] p-3.5 pl-5 text-sm text-rose-100 before:absolute before:inset-y-0 before:left-0 before:w-1 before:bg-rose-400"
    >
      {title && <p className="font-semibold">{title}</p>}
      <p>{message}</p>
      {apiErr && apiErr.details.length > 0 && (
        <ul className="mt-1 list-disc pl-5 text-rose-200/90">
          {apiErr.details.map((d, i) => (
            <li key={i}>
              {d.field ? <strong>{d.field}: </strong> : null}
              {d.issue ?? JSON.stringify(d)}
            </li>
          ))}
        </ul>
      )}
      {hint && <p className="mt-1">{hint}</p>}
    </div>
  );
}

export function EmptyState({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-xl border border-dashed border-white/10 bg-white/[0.02] px-6 py-9 text-center text-sm text-fg-muted">
      <span className="grid h-11 w-11 place-items-center rounded-full bg-white/[0.05] text-fg-faint">
        <Icon name="inbox" className="h-5 w-5" />
      </span>
      <div>{children}</div>
    </div>
  );
}

interface QueryLike<T> {
  isLoading: boolean;
  error: unknown;
  data: T | undefined;
}

/**
 * Renders loading / error / empty states for a query and calls children with the data otherwise.
 * `isEmpty` decides when to show the empty message.
 */
export function QueryState<T>({
  query,
  empty = 'Nothing here yet.',
  isEmpty,
  children,
}: {
  query: QueryLike<T>;
  empty?: ReactNode;
  isEmpty?: (data: T) => boolean;
  children: (data: T) => ReactNode;
}) {
  if (query.isLoading) return <Spinner />;
  if (query.error) return <ErrorMessage error={query.error} />;
  if (query.data === undefined) return <EmptyState>{empty}</EmptyState>;
  if (isEmpty?.(query.data)) return <EmptyState>{empty}</EmptyState>;
  return <>{children(query.data)}</>;
}
