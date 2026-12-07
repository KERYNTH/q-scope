import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { api, session, unwrap } from "../../api/client";
import { AuthContext, type AuthState } from "./authContext";

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [hasToken, setHasToken] = useState(() => session.load() !== null);
  const [expired, setExpired] = useState(false);

  const signOut = useCallback(() => {
    session.set(null);
    setHasToken(false);
    queryClient.clear();
  }, [queryClient]);

  useEffect(() => {
    session.onExpired(() => {
      setExpired(true);
      setHasToken(false);
      queryClient.clear();
    });
    return () => session.onExpired(null);
  }, [queryClient]);

  const me = useQuery({
    queryKey: ["me"],
    queryFn: () => unwrap(api.GET("/auth/me")),
    enabled: hasToken,
    retry: false,
    staleTime: Infinity,
  });

  const signIn = useCallback(
    async (email: string, password: string) => {
      const login = await unwrap(
        api.POST("/auth/login", { body: { email, password } }),
      );
      session.set(login.access_token);
      setExpired(false);
      setHasToken(true);
      await queryClient.invalidateQueries({ queryKey: ["me"] });
    },
    [queryClient],
  );

  const value = useMemo<AuthState>(
    () => ({
      user: hasToken ? (me.data ?? null) : null,
      checking: hasToken && me.isPending,
      expired,
      signIn,
      signOut,
    }),
    [hasToken, me.data, me.isPending, expired, signIn, signOut],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
