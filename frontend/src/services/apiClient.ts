import type { components } from "../types/apiSchema";

export type HealthResponse = components["schemas"]["HealthResponse"];
export type ProblemDetails = components["schemas"]["ProblemDetails"];

const API_BASE_PATH = "/api/v1";

/** Error carrying the backend's stable error_code (RFC 9457 problem details). */
export class ApiError extends Error {
  readonly statusCode: number;
  readonly errorCode: string;

  constructor(statusCode: number, errorCode: string, title: string) {
    super(title);
    this.name = "ApiError";
    this.statusCode = statusCode;
    this.errorCode = errorCode;
  }
}

async function requestJson<ResponseBody>(path: string): Promise<ResponseBody> {
  const response = await fetch(`${API_BASE_PATH}${path}`);
  if (!response.ok) {
    const problem = (await response
      .json()
      .catch(() => null)) as ProblemDetails | null;
    throw new ApiError(
      response.status,
      problem?.error_code ?? "INTERNAL_ERROR",
      problem?.title ?? response.statusText,
    );
  }
  return (await response.json()) as ResponseBody;
}

export function fetchBackendHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/health");
}
