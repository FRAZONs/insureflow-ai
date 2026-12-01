import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { AuthProvider } from '../auth/AuthContext';
import { RequireRole } from '../auth/RequireRole';
import { RegisterPage } from '../pages/auth/RegisterPage';

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

const unauth = () => json(401, { error: { code: 'INVALID_REFRESH_TOKEN', message: 'No session' } });

function renderWithProviders(ui: React.ReactNode, path = '/') {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <AuthProvider>{ui}</AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('register form validation (FR-ID-01/02)', () => {
  const fetchMock = vi.fn();
  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal('fetch', fetchMock);
  });
  afterEach(() => vi.unstubAllGlobals());

  it('shows field errors and does not call the API for invalid input', async () => {
    fetchMock.mockImplementation(async () => unauth());
    const user = userEvent.setup();
    renderWithProviders(<RegisterPage />);

    await user.click(screen.getByRole('button', { name: 'Create account' }));
    expect(await screen.findByText('Enter your full name')).toBeInTheDocument();
    expect(screen.getByText('Email is required')).toBeInTheDocument();
    expect(screen.getByText('Password must be at least 10 characters')).toBeInTheDocument();

    await user.type(screen.getByLabelText('Full name'), 'Asha Rao');
    await user.type(screen.getByLabelText('Email'), 'asha@example.com');
    await user.type(screen.getByLabelText('Password'), 'onlyletters');
    await user.type(screen.getByLabelText('Confirm password'), 'different1');
    await user.click(screen.getByRole('button', { name: 'Create account' }));

    expect(await screen.findByText('Password needs at least one digit')).toBeInTheDocument();
    expect(screen.getByText('Passwords do not match')).toBeInTheDocument();
    const registerCalls = fetchMock.mock.calls.filter(([p]) => p === '/api/auth/register');
    expect(registerCalls).toHaveLength(0);
  });

  it('shows the server WEAK_PASSWORD message and details', async () => {
    fetchMock.mockImplementation(async (path: string) =>
      path === '/api/auth/register'
        ? json(400, {
            error: {
              code: 'WEAK_PASSWORD',
              message: 'Password does not meet the policy.',
              details: [{ field: 'password', issue: 'appears on the common-password list' }],
            },
          })
        : unauth(),
    );
    const user = userEvent.setup();
    renderWithProviders(<RegisterPage />);

    await user.type(screen.getByLabelText('Full name'), 'Asha Rao');
    await user.type(screen.getByLabelText('Email'), 'asha@example.com');
    await user.type(screen.getByLabelText('Password'), 'password123');
    await user.type(screen.getByLabelText('Confirm password'), 'password123');
    await user.click(screen.getByRole('button', { name: 'Create account' }));

    expect(await screen.findByText('Password does not meet the policy.')).toBeInTheDocument();
    expect(screen.getByText('appears on the common-password list')).toBeInTheDocument();
  });
});

describe('role-based routing', () => {
  const fetchMock = vi.fn();
  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal('fetch', fetchMock);
  });
  afterEach(() => vi.unstubAllGlobals());

  const routes = (
    <Routes>
      <Route path="/login" element={<p>Login page</p>} />
      <Route path="/dashboard" element={<RequireRole roles={['CLIENT']}><p>Client area</p></RequireRole>} />
      <Route path="/admin" element={<RequireRole roles={['ADMIN']}><p>Admin area</p></RequireRole>} />
    </Routes>
  );

  it('redirects to /login without a session', async () => {
    fetchMock.mockImplementation(async () => unauth());
    renderWithProviders(routes, '/dashboard');
    expect(await screen.findByText('Login page')).toBeInTheDocument();
  });

  it('restores the session via refresh and sends an ADMIN to the admin area', async () => {
    fetchMock.mockImplementation(async (path: string) =>
      path === '/api/auth/refresh'
        ? json(200, {
            access_token: 'a',
            token_type: 'Bearer',
            expires_in: 900,
            user: { id: 'u1', email: 'a@x.io', full_name: 'Admin', role: 'ADMIN', is_active: true },
          })
        : unauth(),
    );
    renderWithProviders(routes, '/dashboard');
    expect(await screen.findByText('Admin area')).toBeInTheDocument();
    await waitFor(() => expect(fetchMock.mock.calls.filter(([p]) => p === '/api/auth/refresh')).toHaveLength(1));
  });
});
