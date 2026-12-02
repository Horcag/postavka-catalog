import { createContext, useContext, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest, type AuthMeResponseDTO, type UserSummaryDTO } from "@/shared/api";

interface AuthContextValue {
  user: UserSummaryDTO | null;
  authenticated: boolean;
  llmConfigured: boolean;
  isLoading: boolean;
  login: (username: string, password: string) => Promise<AuthMeResponseDTO>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export const AUTH_QUERY_KEY = ["auth", "me"] as const;

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();

  const meQuery = useQuery({
    queryKey: AUTH_QUERY_KEY,
    queryFn: () => apiRequest<AuthMeResponseDTO>("auth/me"),
    retry: false,
    staleTime: 60_000,
  });

  const loginMutation = useMutation({
    mutationFn: (creds: { username: string; password: string }) =>
      apiRequest<AuthMeResponseDTO>("auth/login", { method: "POST", body: creds }),
    onSuccess: (data) => {
      queryClient.setQueryData(AUTH_QUERY_KEY, data);
      void queryClient.invalidateQueries({ queryKey: ["marks"] });
      void queryClient.invalidateQueries({ queryKey: ["catalog"] });
    },
  });

  const logoutMutation = useMutation({
    mutationFn: () => apiRequest<{ ok: boolean }>("auth/logout", { method: "POST" }),
    onSuccess: () => {
      queryClient.setQueryData<AuthMeResponseDTO>(AUTH_QUERY_KEY, {
        authenticated: false,
        user: null,
        llmConfigured: meQuery.data?.llmConfigured ?? false,
      });
      queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== "auth" });
    },
  });

  const value: AuthContextValue = {
    user: meQuery.data?.user ?? null,
    authenticated: Boolean(meQuery.data?.authenticated && meQuery.data?.user),
    llmConfigured: Boolean(meQuery.data?.llmConfigured),
    isLoading: meQuery.isLoading,
    login: (username, password) => loginMutation.mutateAsync({ username, password }),
    logout: async () => {
      await logoutMutation.mutateAsync();
    },
    refreshUser: async () => {
      await queryClient.invalidateQueries({ queryKey: AUTH_QUERY_KEY });
    },
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
