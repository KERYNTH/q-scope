import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";

export const BASE = `${window.location.origin}/api/v1`;
export const server = setupServer();
export { http, HttpResponse };

export const problem = (
  status: number,
  error_code: string,
  title: string,
  extra = {},
) =>
  HttpResponse.json(
    { type: "about:blank", title, status, error_code, ...extra },
    { status, headers: { "content-type": "application/problem+json" } },
  );

export const researcher = {
  user_id: "11111111-1111-4111-8111-111111111111",
  email: "r@example.com",
  role: "researcher",
};
