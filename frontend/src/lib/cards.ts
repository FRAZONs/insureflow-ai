/**
 * Simulated payment card → token mapping (docs/CONTRACTS.md §7, FR-BIL-02).
 * The card number never leaves the browser: only the token, brand and last4 are sent.
 */
export type PaymentToken = 'tok_success' | 'tok_declined' | 'tok_insufficient_funds';

export interface CardTokenResult {
  payment_token: PaymentToken;
  brand: string;
  last4: string;
}

export const TEST_CARDS: { number: string; outcome: string }[] = [
  { number: '4242 4242 4242 4242', outcome: 'Payment succeeds' },
  { number: '4000 0000 0000 0002', outcome: 'Card declined' },
  { number: '4000 0000 0000 9995', outcome: 'Insufficient funds' },
];

const TOKENS: Record<string, PaymentToken> = {
  '4242424242424242': 'tok_success',
  '4000000000000002': 'tok_declined',
  '4000000000009995': 'tok_insufficient_funds',
};

export function normalizeCardNumber(input: string): string {
  return input.replace(/[\s-]/g, '');
}

export function detectBrand(digits: string): string {
  if (digits.startsWith('4')) return 'VISA';
  if (/^5[1-5]/.test(digits)) return 'MASTERCARD';
  if (/^3[47]/.test(digits)) return 'AMEX';
  return 'UNKNOWN';
}

/** Returns the simulated token for a test card, or null when the number is not a supported test card. */
export function cardToToken(cardNumber: string): CardTokenResult | null {
  const digits = normalizeCardNumber(cardNumber);
  const token = TOKENS[digits];
  if (!token) return null;
  return { payment_token: token, brand: detectBrand(digits), last4: digits.slice(-4) };
}
