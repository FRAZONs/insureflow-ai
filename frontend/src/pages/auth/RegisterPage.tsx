import { useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { Link, useNavigate } from 'react-router-dom';
import { authApi } from '../../api/endpoints';
import { useAuth } from '../../auth/AuthContext';
import { Button, Field } from '../../components/ui';
import { ErrorMessage } from '../../components/ui/QueryState';
import { AuthShell } from './AuthShell';
import { registerSchema, type RegisterValues } from './registerSchema';

export function RegisterPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState<unknown>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<RegisterValues>({ resolver: zodResolver(registerSchema) });

  const onSubmit = handleSubmit(async ({ confirm_password: _unused, phone, ...values }) => {
    void _unused;
    setError(null);
    try {
      await authApi.register({ ...values, ...(phone ? { phone } : {}) });
      await login(values.email, values.password);
      navigate('/profile', { replace: true });
    } catch (e) {
      setError(e);
    }
  });

  return (
    <AuthShell title="Create your account" subtitle="Get covered in minutes. No paperwork, no phone calls.">
      <form onSubmit={onSubmit} noValidate className="space-y-4">
        <ErrorMessage error={error} />
        <Field id="full_name" label="Full name" error={errors.full_name?.message}>
          <input id="full_name" autoComplete="name" className="input" {...register('full_name')} />
        </Field>
        <Field id="email" label="Email" error={errors.email?.message}>
          <input id="email" type="email" autoComplete="email" className="input" {...register('email')} />
        </Field>
        <Field id="phone" label="Phone (optional)" error={errors.phone?.message}>
          <input id="phone" type="tel" autoComplete="tel" placeholder="+919876543210" className="input" {...register('phone')} />
        </Field>
        <Field
          id="password"
          label="Password"
          error={errors.password?.message}
          hint="At least 10 characters, with a letter and a digit."
        >
          <input id="password" type="password" autoComplete="new-password" className="input" {...register('password')} />
        </Field>
        <Field id="confirm_password" label="Confirm password" error={errors.confirm_password?.message}>
          <input id="confirm_password" type="password" autoComplete="new-password" className="input" {...register('confirm_password')} />
        </Field>
        <Button type="submit" className="w-full" loading={isSubmitting}>
          Create account
        </Button>
        <p className="text-center text-sm text-fg-muted">
          Already registered?{' '}
          <Link to="/login" className="text-accent hover:underline">
            Sign in
          </Link>
        </p>
      </form>
    </AuthShell>
  );
}
