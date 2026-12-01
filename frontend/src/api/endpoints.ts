import { api, qs } from './client';
import type {
  Claim,
  ClaimCreate,
  Customer,
  CustomerCreate,
  CustomerDocument,
  Invoice,
  Page,
  Payment,
  PaymentResponse,
  Policy,
  Product,
  Quote,
  QuoteCreate,
  Stats,
  TokenResponse,
  User,
} from './types';

type Query = Record<string, string | number | boolean | null | undefined>;

/** Some list endpoints may return a bare array instead of a Page; normalise to a Page. */
export function asPage<T>(data: Page<T> | T[] | undefined): Page<T> {
  if (!data) return { items: [], page: 1, per_page: 0, total: 0, pages: 0 };
  if (Array.isArray(data)) return { items: data, page: 1, per_page: data.length, total: data.length, pages: 1 };
  return { ...data, items: data.items ?? [] };
}

async function getPage<T>(path: string, query: Query = {}): Promise<Page<T>> {
  return asPage(await api<Page<T> | T[]>(path + qs(query)));
}

// ---- auth ---------------------------------------------------------------------------------
export const authApi = {
  login: (email: string, password: string) =>
    api<TokenResponse>('/api/auth/login', { method: 'POST', body: { email, password }, skipAuthRetry: true }),
  refresh: () => api<TokenResponse>('/api/auth/refresh', { method: 'POST', skipAuthRetry: true }),
  register: (body: { email: string; password: string; full_name: string; phone?: string }) =>
    api<User>('/api/auth/register', { method: 'POST', body, skipAuthRetry: true }),
  logout: () => api<void>('/api/auth/logout', { method: 'POST', skipAuthRetry: true }),
  me: () => api<User>('/api/auth/me'),
};

// ---- users (admin) --------------------------------------------------------------------------
export const usersApi = {
  list: (query: Query = {}) => getPage<User>('/api/users', query),
  create: (body: { email: string; password: string; full_name: string; phone?: string; role: 'AGENT' | 'ADMIN' }) =>
    api<User>('/api/users', { method: 'POST', body }),
};

// ---- customers ------------------------------------------------------------------------------
export const customersApi = {
  get: (id: string) => api<Customer>(`/api/customers/${id}`),
  create: (body: CustomerCreate) => api<Customer>('/api/customers', { method: 'POST', body }),
  update: (id: string, body: Partial<CustomerCreate>) =>
    api<Customer>(`/api/customers/${id}`, { method: 'PATCH', body }),
  list: (query: Query = {}) => getPage<Customer>('/api/customers', query),
  uploadDocument: (id: string, docType: string, file: File) => {
    const form = new FormData();
    form.append('doc_type', docType);
    form.append('file', file);
    return api<CustomerDocument>(`/api/customers/${id}/documents`, { method: 'POST', body: form });
  },
  documentPath: (id: string, docId: string) => `/api/customers/${id}/documents/${docId}`,
  setKyc: (id: string, status: 'VERIFIED' | 'REJECTED', reason: string) =>
    api<Customer>(`/api/customers/${id}/kyc`, { method: 'PUT', body: { status, reason } }),
};

// ---- products / policies --------------------------------------------------------------------
export const productsApi = {
  list: (line?: string) => getPage<Product>('/api/products', { line, active: true, per_page: 100 }),
};

export const policiesApi = {
  list: (query: Query = {}) => getPage<Policy>('/api/policies', query),
  get: (id: string) => api<Policy>(`/api/policies/${id}`),
  apply: (quoteId: string) => api<Policy>('/api/policies', { method: 'POST', body: { quote_id: quoteId } }),
  cancel: (id: string, reason: string) =>
    api<Policy>(`/api/policies/${id}/cancel`, { method: 'POST', body: { reason } }),
  decide: (id: string, decision: 'APPROVE' | 'REJECT', reason: string) =>
    api<Policy>(`/api/policies/${id}`, { method: 'PUT', body: { decision, reason } }),
};

// ---- quotes ---------------------------------------------------------------------------------
export const quotesApi = {
  create: (body: QuoteCreate) => api<Quote>('/api/quotes', { method: 'POST', body }),
  get: (id: string) => api<Quote>(`/api/quotes/${id}`),
  accept: (id: string) => api<Quote>(`/api/quotes/${id}/accept`, { method: 'POST' }),
  listForCustomer: (customerId: string, query: Query = {}) =>
    getPage<Quote>(`/api/quotes/customer/${customerId}`, query),
};

// ---- claims ---------------------------------------------------------------------------------
export const claimsApi = {
  create: (body: ClaimCreate) => api<Claim>('/api/claims', { method: 'POST', body }),
  get: (id: string) => api<Claim>(`/api/claims/${id}`),
  list: (query: Query = {}) => getPage<Claim>('/api/claims', query),
  listForCustomer: (customerId: string, query: Query = {}) =>
    getPage<Claim>(`/api/claims/customer/${customerId}`, query),
  uploadDocument: (id: string, file: File) => {
    const form = new FormData();
    form.append('file', file);
    return api<unknown>(`/api/claims/${id}/documents`, { method: 'POST', body: form });
  },
  setStatus: (id: string, body: { status: string; comment: string; approved_amount?: { amount: number; currency: string } }) =>
    api<Claim>(`/api/claims/${id}/status`, { method: 'PUT', body }),
};

// ---- billing --------------------------------------------------------------------------------
export const paymentsApi = {
  create: (
    body: { policy_id: string; payment_token: string; brand: string; last4: string },
    idempotencyKey: string,
  ) =>
    api<PaymentResponse>('/api/payments', {
      method: 'POST',
      body,
      headers: { 'Idempotency-Key': idempotencyKey },
    }),
  list: (query: Query = {}) => getPage<Payment>('/api/payments', query),
  listForCustomer: (customerId: string, query: Query = {}) =>
    getPage<Payment>(`/api/payments/customer/${customerId}`, query),
  invoice: (id: string) => api<Invoice>(`/api/invoices/${id}`),
};

// ---- admin stats ----------------------------------------------------------------------------
export const STAT_AREAS = ['identity', 'customers', 'policies', 'quotes', 'claims', 'billing'] as const;
export type StatArea = (typeof STAT_AREAS)[number];

export const adminApi = {
  stats: (area: StatArea) => api<Stats>(`/api/admin/${area}/stats`),
};
