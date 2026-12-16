import { QueryClient } from '@tanstack/vue-query'
import { ApiError, RedeError } from '@/api/erros'

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      refetchOnWindowFocus: false,
      // Erros de contrato (4xx) não melhoram tentando de novo; só rede e 503.
      retry: (n, e) => n < 2 && (e instanceof RedeError || (e instanceof ApiError && e.status === 503)),
    },
  },
})
