import { useQuery } from '@tanstack/react-query';
import { ApiError } from '../api/client';
import { customersApi } from '../api/endpoints';
import type { Customer } from '../api/types';
import { useUser } from '../auth/AuthContext';

/** The current CLIENT's customer profile (id = user.id). Resolves to null when no profile exists yet (404). */
export function useMyCustomer() {
  const user = useUser();
  return useQuery<Customer | null>({
    queryKey: ['customer', user.id],
    queryFn: async () => {
      try {
        return await customersApi.get(user.id);
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null;
        throw e;
      }
    },
  });
}
