import { createContext, useContext } from "react";
import type { components } from "../../types/apiSchema";

export type CurrentUser = components["schemas"]["UserResponse"];

export interface AuthState {
  user: CurrentUser | null;
  /** True while a stored token is being checked after a reload. */
  checking: boolean;
  /** True when the last sign-in ended because the token expired. */
  expired: boolean;
  signIn(email: string, password: string): Promise<void>;
  signOut(): void;
}

export const AuthContext = createContext<AuthState | null>(null);

export function useAuth(): AuthState {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside AuthProvider");
  return value;
}
