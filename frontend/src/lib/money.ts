import type { Money } from '../api/types';

const inr = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

/** Converts a rupee amount (as typed in the UI) to integer paise. */
export function rupeesToPaise(rupees: number | string): number {
  const value = typeof rupees === 'string' ? Number(rupees.replace(/,/g, '').trim()) : rupees;
  if (!Number.isFinite(value)) throw new Error('Invalid rupee amount');
  return Math.round(value * 100);
}

/** Converts integer paise to rupees (for pre-filling inputs only, never for arithmetic on money). */
export function paiseToRupees(paise: number): number {
  return paise / 100;
}

/** Builds an API Money object from a rupee amount. */
export function toMoney(rupees: number | string): Money {
  return { amount: rupeesToPaise(rupees), currency: 'INR' };
}

/** Formats a Money object (or raw paise) as ₹ with Indian digit grouping, e.g. ₹12,50,000.00. */
export function formatMoney(value: Money | number | null | undefined): string {
  if (value === null || value === undefined) return '—';
  const paise = typeof value === 'number' ? value : value.amount;
  if (typeof paise !== 'number' || !Number.isFinite(paise)) return '—';
  return inr.format(paise / 100);
}

/** Formats a plain number with Indian grouping (no currency), e.g. 1,23,456. */
export function formatNumber(n: number): string {
  return new Intl.NumberFormat('en-IN').format(n);
}
