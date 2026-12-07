import createClient, { type Middleware } from "openapi-fetch";
import type { components, paths } from "../types/apiSchema";

export type Problem = components["schemas"]["ProblemDetails"];

/** An error answer from the API (RFC 9457), carrying its stable error_code. */
export class ApiError extends Error {
  readonly status: number;
  readonly errorCode: string;
  readonly detail: string | undefined;
  readonly invalidFields: { field_name: string; message: string }[];

  constructor(status: number, problem: Partial<Problem> | null) {
    super(problem?.title ?? "Something went wrong");
    this.name = "ApiError";
    this.status = status;
    this.errorCode = problem?.error_code ?? "INTERNAL_ERROR";
    this.detail = problem?.detail;
    this.invalidFields = problem?.invalid_fields ?? [];
  }
}

// The token lives in memory and in sessionStorage, so a reload keeps you signed in but closing
// the tab does not. It is never put in a URL or in localStorage.
const TOKEN_KEY = "qscope.token";
let accessToken: string | null = null;
let onSessionExpired: (() => void) | null = null;

export const session = {
  load(): string | null {
    accessToken ??= window.sessionStorage.getItem(TOKEN_KEY);
    return accessToken;
  },
  set(token: string | null): void {
    accessToken = token;
    if (token) window.sessionStorage.setItem(TOKEN_KEY, token);
    else window.sessionStorage.removeItem(TOKEN_KEY);
  },
  /** Called when a request made with a token is answered 401 (expired or revoked). */
  onExpired(callback: (() => void) | null): void {
    onSessionExpired = callback;
  },
};

const authMiddleware: Middleware = {
  onRequest({ request }) {
    const token = session.load();
    if (token) request.headers.set("Authorization", `Bearer ${token}`);
    return request;
  },
  onResponse({ response }) {
    if (response.status === 401 && session.load()) {
      session.set(null);
      onSessionExpired?.();
    }
    return response;
  },
};

export const api = createClient<paths>({
  baseUrl: `${window.location.origin}/api/v1`,
  // Looked up at call time (not captured at start-up) so tests can replace fetch.
  fetch: (request) => globalThis.fetch(request),
});
api.use(authMiddleware);

/** Turns an openapi-fetch result into its data, or throws an ApiError. */
export async function unwrap<T>(
  request: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await request;
  if (error !== undefined || data === undefined) {
    throw new ApiError(response.status, (error as Partial<Problem>) ?? null);
  }
  return data;
}

/** Plain-language text for any error. */
export function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    return error.detail ? `${error.message}. ${error.detail}` : error.message;
  }
  return "The server could not be reached. Check your connection and try again.";
}
