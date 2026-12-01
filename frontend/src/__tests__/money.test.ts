import { describe, expect, it } from 'vitest';
import { formatMoney, paiseToRupees, rupeesToPaise, toMoney } from '../lib/money';
import { formatDate } from '../lib/dates';

describe('money (skill.md §5.1: integer paise)', () => {
  it('converts rupees to integer paise without float drift', () => {
    expect(rupeesToPaise(1)).toBe(100);
    expect(rupeesToPaise(1000000)).toBe(100000000); // ₹10 lakh
    expect(rupeesToPaise(0.1 + 0.2)).toBe(30);
    expect(rupeesToPaise('12,500.75')).toBe(1250075);
    expect(Number.isInteger(rupeesToPaise(19.99))).toBe(true);
  });

  it('rejects invalid amounts', () => {
    expect(() => rupeesToPaise('abc')).toThrow();
  });

  it('builds a Money object in INR', () => {
    expect(toMoney(500)).toEqual({ amount: 50000, currency: 'INR' });
    expect(paiseToRupees(1250000)).toBe(12500);
  });

  it('formats with ₹ and Indian digit grouping', () => {
    expect(formatMoney({ amount: 1250000, currency: 'INR' })).toBe('₹12,500.00');
    expect(formatMoney({ amount: 100000000, currency: 'INR' })).toBe('₹10,00,000.00');
    expect(formatMoney(123456789)).toBe('₹12,34,567.89');
    expect(formatMoney(null)).toBe('—');
  });

  it('formats dates as YYYY-MM-DD', () => {
    expect(formatDate('2026-12-01T10:00:00Z')).toBe('2026-12-01');
    expect(formatDate('2026-12-01')).toBe('2026-12-01');
    expect(formatDate(null)).toBe('—');
  });
});
