import { MutationCache, QueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ApiError, formatApiError } from "./api";
export const queryClient = new QueryClient({ mutationCache: new MutationCache({
  onError: (error, _variables, _context, mutation) => {
    if (!mutation.options.onError) toast.error(error instanceof ApiError ? formatApiError(error.body) : "Could not save changes. Check your connection and try again.");
  },
}) });
