import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { session } from "../api/client";
import { renderApp } from "./renderApp";
import {
  BASE,
  http,
  HttpResponse,
  problem,
  researcher,
  server,
} from "./server";

const emptyDatasets = http.get(`${BASE}/datasets`, () =>
  HttpResponse.json({
    items: [],
    page: { page_number: 1, page_size: 20, total_item_count: 0 },
  }),
);

async function fillLogin(email: string, password: string) {
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText("Email"), email);
  await user.type(screen.getByLabelText("Password"), password);
  await user.click(screen.getByRole("button", { name: "Sign in" }));
}

describe("signing in", () => {
  it("sends a signed-out visitor to the sign-in page", async () => {
    renderApp("/datasets");
    expect(
      await screen.findByRole("heading", { name: "Sign in to Q-Scope" }),
    ).toBeInTheDocument();
  });

  it("signs in, shows the datasets page and keeps the token only for the session", async () => {
    server.use(
      http.post(`${BASE}/auth/login`, () =>
        HttpResponse.json({
          access_token: "tok",
          token_type: "bearer",
          expires_in_seconds: 900,
        }),
      ),
      http.get(`${BASE}/auth/me`, ({ request }) =>
        request.headers.get("authorization") === "Bearer tok"
          ? HttpResponse.json(researcher)
          : problem(401, "AUTHENTICATION_FAILED", "Not signed in"),
      ),
      emptyDatasets,
    );
    renderApp("/login");
    await fillLogin("r@example.com", "correct horse");
    expect(await screen.findByText("No datasets yet")).toBeInTheDocument();
    expect(screen.getByText("r@example.com")).toBeInTheDocument();
    expect(window.localStorage.length).toBe(0);
  });

  it("gives the same generic message for a wrong password", async () => {
    server.use(
      http.post(`${BASE}/auth/login`, () =>
        problem(401, "AUTHENTICATION_FAILED", "Authentication failed"),
      ),
    );
    renderApp("/login");
    await fillLogin("r@example.com", "wrong");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Email or password is incorrect.",
    );
  });

  it("tells the user to wait when sign-in is throttled", async () => {
    server.use(
      http.post(`${BASE}/auth/login`, () =>
        problem(429, "RATE_LIMITED", "Too many"),
      ),
    );
    renderApp("/login");
    await fillLogin("r@example.com", "x");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Too many attempts",
    );
  });

  it("returns to the sign-in page with a notice when the session expires", async () => {
    session.set("old");
    server.use(
      http.get(`${BASE}/auth/me`, () => HttpResponse.json(researcher)),
      http.get(`${BASE}/datasets`, () =>
        problem(401, "TOKEN_EXPIRED", "Token expired"),
      ),
    );
    renderApp("/datasets");
    expect(
      await screen.findByText("Your session ended. Please sign in again."),
    ).toBeInTheDocument();
    await waitFor(() => expect(session.load()).toBeNull());
  });
});
