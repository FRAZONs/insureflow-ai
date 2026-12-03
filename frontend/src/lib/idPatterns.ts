/**
 * Client-side mirror of insureflow_common.patterns (FR-CUS-01/04). The server checks again; these only give
 * early feedback. Structural checks only: a number that passes may still not exist.
 */

const D = [
  [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
  [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
  [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
  [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
  [4, 0, 1, 2, 3, 9, 5, 6, 7, 8],
  [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
  [6, 5, 9, 8, 7, 1, 0, 4, 3, 2],
  [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
  [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
  [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
];
const P = [
  [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
  [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
  [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
  [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
  [9, 4, 5, 3, 1, 2, 6, 8, 7, 0],
  [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
  [2, 7, 9, 3, 8, 0, 6, 4, 1, 5],
  [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
];

export function verhoeffValid(digits: string): boolean {
  let c = 0;
  [...digits].reverse().forEach((ch, i) => {
    c = D[c][P[i % 8][Number(ch)]];
  });
  return c === 0;
}

export function normalizeId(raw: string): string {
  return raw.replace(/[\s-]/g, '').toUpperCase();
}

/** Same messages as the server. Returns null when the number looks valid. */
export function idNumberIssue(docType: string, raw: string): string | null {
  const v = normalizeId(raw);
  switch (docType) {
    case 'AADHAAR':
      if (!/^[2-9]\d{11}$/.test(v)) return 'An Aadhaar number has 12 digits and does not start with 0 or 1.';
      return verhoeffValid(v) ? null : 'This is not a valid Aadhaar number (check digit mismatch).';
    case 'PAN':
      return /^[A-Z]{3}[ABCFGHJLPT][A-Z]\d{4}[A-Z]$/.test(v) ? null : 'A PAN looks like ABCPE1234F (5 letters, 4 digits, 1 letter).';
    case 'PASSPORT':
      return /^[A-PR-WY][1-9]\d{5}[1-9]$/.test(v) ? null : 'An Indian passport number is 1 letter and 7 digits, like K1234567.';
    case 'DRIVING_LICENSE':
      return /^[A-Z]{2}\d{2}(19|20)\d{2}\d{7}$/.test(v)
        ? null
        : 'A driving licence number looks like MH12 20110012345 (state, RTO, year, 7 digits).';
    default:
      return /^[A-Z0-9]{5,20}$/.test(v) ? null : 'Invalid format for this document type.';
  }
}

export function phoneIssue(raw: string): string | null {
  const v = raw.replace(/[\s()-]/g, '');
  if (/^(?:\+?91)?[6-9]\d{9}$/.test(v) || /^\+(?!91)[1-9]\d{7,14}$/.test(v)) return null;
  return 'Enter a 10-digit Indian mobile number (starting 6-9, optional +91) or an international number with +.';
}

/** Document types whose number the customer must type in (ADDRESS_PROOF has no standard number). */
export const NUMBERED_DOC_TYPES = ['AADHAAR', 'PAN', 'PASSPORT', 'DRIVING_LICENSE'];
