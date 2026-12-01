import { describe, expect, it } from 'vitest';
import { cardToToken } from '../lib/cards';

describe('simulated card → token (CONTRACTS §7, FR-BIL-02)', () => {
  it('maps the success card', () => {
    expect(cardToToken('4242 4242 4242 4242')).toEqual({ payment_token: 'tok_success', brand: 'VISA', last4: '4242' });
  });

  it('maps the declined card', () => {
    expect(cardToToken('4000 0000 0000 0002')).toEqual({ payment_token: 'tok_declined', brand: 'VISA', last4: '0002' });
  });

  it('maps the insufficient-funds card, ignoring spaces and dashes', () => {
    expect(cardToToken('4000-0000-0000-9995')).toEqual({
      payment_token: 'tok_insufficient_funds',
      brand: 'VISA',
      last4: '9995',
    });
  });

  it('rejects any other number and never echoes the PAN', () => {
    expect(cardToToken('5555 5555 5555 4444')).toBeNull();
    expect(cardToToken('')).toBeNull();
    const result = cardToToken('4242424242424242');
    expect(JSON.stringify(result)).not.toContain('42424242');
  });
});
