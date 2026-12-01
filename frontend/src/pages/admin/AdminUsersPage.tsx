import { useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { usersApi } from '../../api/endpoints';
import { Button, Card, Field, Notice, PageHeader, Pager, StatusBadge, TableWrap } from '../../components/ui';
import { ErrorMessage, QueryState } from '../../components/ui/QueryState';
import { formatDate } from '../../lib/dates';

const schema = z.object({
  full_name: z.string().trim().min(2, 'Enter a name').max(120),
  email: z.string().trim().email('Enter a valid email'),
  phone: z
    .string()
    .trim()
    .regex(/^(\+?\d{10,15})?$/, 'Enter 10–15 digits, optionally starting with +')
    .optional(),
  role: z.enum(['AGENT', 'ADMIN']),
  password: z
    .string()
    .min(10, 'At least 10 characters')
    .regex(/[A-Za-z]/, 'Needs a letter')
    .regex(/\d/, 'Needs a digit'),
});
type Values = z.infer<typeof schema>;

export function AdminUsersPage() {
  const [role, setRole] = useState('');
  const [page, setPage] = useState(1);
  const users = useQuery({
    queryKey: ['admin', 'users', role, page],
    queryFn: () => usersApi.list({ role, page, per_page: 20 }),
  });
  return (
    <div className="space-y-4">
      <PageHeader title="Users" />
      <div className="grid gap-4 xl:grid-cols-3">
        <Card className="xl:col-span-2" title="All users">
          <div className="mb-3">
            <label htmlFor="role_filter" className="sr-only">
              Role
            </label>
            <select
              id="role_filter"
              className="input w-40"
              value={role}
              onChange={(e) => {
                setRole(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All roles</option>
              <option value="CLIENT">Clients</option>
              <option value="AGENT">Agents</option>
              <option value="ADMIN">Admins</option>
            </select>
          </div>
          <QueryState query={users} isEmpty={(d) => d.items.length === 0} empty="No users found.">
            {(d) => (
              <>
                <TableWrap>
                  <table className="table">
                    <thead>
                      <tr>
                        <th scope="col">Name</th>
                        <th scope="col">Email</th>
                        <th scope="col">Role</th>
                        <th scope="col">Status</th>
                        <th scope="col">Created</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.06]">
                      {d.items.map((u) => (
                        <tr key={u.id}>
                          <td>{u.full_name}</td>
                          <td>{u.email}</td>
                          <td>{u.role}</td>
                          <td>
                            <StatusBadge status={u.is_active ? 'ACTIVE' : 'CANCELLED'} />
                          </td>
                          <td>{formatDate(u.created_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </TableWrap>
                <Pager page={d.page} pages={d.pages} onChange={setPage} />
              </>
            )}
          </QueryState>
        </Card>
        <CreateUser />
      </div>
    </div>
  );
}

function CreateUser() {
  const qc = useQueryClient();
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { role: 'AGENT' } });
  const create = useMutation({
    mutationFn: ({ phone, ...v }: Values) => usersApi.create({ ...v, ...(phone ? { phone } : {}) }),
    onSuccess: () => {
      reset({ role: 'AGENT', full_name: '', email: '', phone: '', password: '' });
      qc.invalidateQueries({ queryKey: ['admin', 'users'] });
    },
  });
  return (
    <Card title="Create staff user">
      <form onSubmit={handleSubmit((v) => create.mutate(v))} noValidate className="space-y-3">
        <ErrorMessage error={create.error} />
        {create.isSuccess && <Notice tone="success">User created.</Notice>}
        <Field id="u_name" label="Full name" error={errors.full_name?.message}>
          <input id="u_name" className="input" {...register('full_name')} />
        </Field>
        <Field id="u_email" label="Email" error={errors.email?.message}>
          <input id="u_email" type="email" className="input" {...register('email')} />
        </Field>
        <Field id="u_phone" label="Phone (optional)" error={errors.phone?.message}>
          <input id="u_phone" type="tel" className="input" {...register('phone')} />
        </Field>
        <Field id="u_role" label="Role" error={errors.role?.message}>
          <select id="u_role" className="input" {...register('role')}>
            <option value="AGENT">Agent</option>
            <option value="ADMIN">Admin</option>
          </select>
        </Field>
        <Field id="u_password" label="Initial password" error={errors.password?.message}>
          <input id="u_password" type="password" autoComplete="new-password" className="input" {...register('password')} />
        </Field>
        <Button type="submit" loading={create.isPending}>
          Create user
        </Button>
      </form>
    </Card>
  );
}
