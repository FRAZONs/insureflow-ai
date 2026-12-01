import type { ReactNode } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import type { Role } from '../api/types';
import { useAuth } from './AuthContext';
import { Spinner } from '../components/ui/QueryState';

export function homeForRole(role: Role): string {
  if (role === 'ADMIN') return '/admin';
  if (role === 'AGENT') return '/agent';
  return '/dashboard';
}

/** Guards a route subtree: unauthenticated users go to /login, the wrong role goes to its own home. */
export function RequireRole({ roles, children }: { roles: Role[]; children: ReactNode }) {
  const { user, initializing } = useAuth();
  const location = useLocation();
  if (initializing) return <Spinner label="Restoring your session…" />;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (!roles.includes(user.role)) return <Navigate to={homeForRole(user.role)} replace />;
  return <>{children}</>;
}

/** "/" → the right area for the current user (or /login). */
export function RoleRedirect() {
  const { user, initializing } = useAuth();
  if (initializing) return <Spinner label="Loading…" />;
  return <Navigate to={user ? homeForRole(user.role) : '/login'} replace />;
}
