import { useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../../auth/AuthContext';
import { homeForRole } from '../../auth/RequireRole';
import { Button, Field } from '../../components/ui';
import { ErrorMessage } from '../../components/ui/QueryState';
import { AuthShell } from './AuthShell';

const schema = z.object({
  email: z.string().trim().min(1, 'Email is required').email('Enter a valid email'),
  password: z.string().min(1, 'Password is required'),
});
type Values = z.infer<typeof schema>;

export function LoginPage() {
  const { login, user } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from;
  const [error, setError] = useState<unknown>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<Values>({ resolver: zodResolver(schema) });

  if (user) return <Navigate to={homeForRole(user.role)} replace />;

  const onSubmit = handleSubmit(async (values) => {
    setError(null);
    try {
      const u = await login(values.email, values.password);
      const home = homeForRole(u.role);
      navigate(from && from.startsWith(home) ? from : home, { replace: true });
    } catch (e) {
      setError(e);
    }
  });

  return (
    <AuthShell title="Welcome back" subtitle="Sign in to manage your cover, claims and payments.">
      <form onSubmit={onSubmit} noValidate className="space-y-4">
        <ErrorMessage error={error} />
        <Field id="email" label="Email" error={errors.email?.message}>
          <input id="email" type="email" autoComplete="email" className="input" {...register('email')} />
        </Field>
        <Field id="password" label="Password" error={errors.password?.message}>
          <input id="password" type="password" autoComplete="current-password" className="input" {...register('password')} />
        </Field>
        <Button type="submit" className="w-full" loading={isSubmitting}>
          Sign in
        </Button>
        <p className="text-center text-sm text-fg-muted">
          New here?{' '}
          <Link to="/register" className="text-accent hover:underline">
            Create an account
          </Link>
        </p>
      </form>
    </AuthShell>
  );
}
