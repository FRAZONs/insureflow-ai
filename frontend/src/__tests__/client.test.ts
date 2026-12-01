import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { api, ApiError, configureAuth } from '../api/client';

function json(status: number, body: unknown, headers: Record<string, string> = {}): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  });
}

describe('api client', () => {
  const fetchMock = vi.fn();

  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal('fetch', fetchMock);
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    configureAuth({ getToken: () => null, refresh: async () => null, onAuthFailure: () => undefined });
  });

  it('parses the error envelope into ApiError', async () => {
    fetchMock.mockResolvedValueOnce(
      json(422, {
        error: {
          code: 'KYC_NOT_VERIFIED',
          message: 'Your KYC is not verified.',
          details: [{ field: 'customer', issue: 'kyc pending' }],
          request_id: 'req-1',
        },
      }),
    );
    const err = await api<never>('/api/policies', { method: 'POST', body: {} }).catch((e) => e as ApiError);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({
      status: 422,
      code: 'KYC_NOT_VERIFIED',
      message: 'Your KYC is not verified.',
      details: [{ field: 'customer', issue: 'kyc pending' }],
      requestId: 'req-1',
    });
  });

  it('falls back to a generic message for non-envelope errors', async () => {
    fetchMock.mockResolvedValueOnce(new Response('<html>Bad gateway</html>', { status: 502 }));
    const err = await api<never>('/api/products').catch((e) => e as ApiError);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.code).toBe('HTTP_502');
    expect(err.message).toMatch(/temporarily unavailable/);
  });

  it('maps network failures to NETWORK_ERROR', async () => {
    fetchMock.mockRejectedValueOnce(new TypeError('Failed to fetch'));
    const err = await api<never>('/api/products').catch((e) => e as ApiError);
    expect(err.code).toBe('NETWORK_ERROR');
  });

  it('sends the bearer token and JSON body', async () => {
    configureAuth({ getToken: () => 'tok-a', refresh: async () => null, onAuthFailure: () => undefined });
    fetchMock.mockResolvedValueOnce(json(201, { id: 'q1' }));
    await expect(api('/api/quotes', { method: 'POST', body: { a: 1 } })).resolves.toEqual({ id: 'q1' });
    const [path, init] = fetchMock.mock.calls[0];
    expect(path).toBe('/api/quotes');
    expect(init.headers.Authorization).toBe('Bearer tok-a');
    expect(init.headers['Content-Type']).toBe('application/json');
    expect(init.body).toBe('{"a":1}');
    expect(init.credentials).toBe('include');
  });

  it('on 401 refreshes once and retries with the new token', async () => {
    let token = 'expired';
    const refresh = vi.fn(async () => {
      token = 'fresh';
      return token;
    });
    const onAuthFailure = vi.fn();
    configureAuth({ getToken: () => token, refresh, onAuthFailure });
    fetchMock
      .mockResolvedValueOnce(json(401, { error: { code: 'TOKEN_EXPIRED', message: 'expired' } }))
      .mockResolvedValueOnce(json(200, { ok: true }));

    await expect(api('/api/policies')).resolves.toEqual({ ok: true });
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock.mock.calls[1][1].headers.Authorization).toBe('Bearer fresh');
    expect(onAuthFailure).not.toHaveBeenCalled();
  });

  it('shares one refresh between concurrent 401s', async () => {
    const refresh = vi.fn(async () => 'fresh');
    configureAuth({ getToken: () => 'old', refresh, onAuthFailure: vi.fn() });
    fetchMock.mockImplementation(async (_path: string, init: RequestInit) =>
      (init.headers as Record<string, string>).Authorization === 'Bearer fresh'
        ? json(200, { ok: true })
        : json(401, { error: { code: 'UNAUTHORIZED', message: 'no' } }),
    );
    await Promise.all([api('/api/a'), api('/api/b')]);
    expect(refresh).toHaveBeenCalledTimes(1);
  });

  it('when refresh fails, reports auth failure and throws the 401', async () => {
    const onAuthFailure = vi.fn();
    configureAuth({ getToken: () => 'expired', refresh: async () => null, onAuthFailure });
    fetchMock.mockResolvedValueOnce(json(401, { error: { code: 'UNAUTHORIZED', message: 'Sign in again.' } }));

    const err = await api<never>('/api/policies').catch((e) => e as ApiError);
    expect(err).toMatchObject({ status: 401, code: 'UNAUTHORIZED' });
    expect(onAuthFailure).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('does not refresh for auth endpoints (skipAuthRetry)', async () => {
    const refresh = vi.fn(async () => 'x');
    configureAuth({ getToken: () => null, refresh, onAuthFailure: vi.fn() });
    fetchMock.mockResolvedValueOnce(json(401, { error: { code: 'INVALID_CREDENTIALS', message: 'Invalid email or password.' } }));
    const err = await api<never>('/api/auth/login', { method: 'POST', body: {}, skipAuthRetry: true }).catch((e) => e as ApiError);
    expect(err.message).toBe('Invalid email or password.');
    expect(refresh).not.toHaveBeenCalled();
  });

  it('returns undefined for 204', async () => {
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));
    await expect(api('/api/auth/logout', { method: 'POST' })).resolves.toBeUndefined();
  });
});
