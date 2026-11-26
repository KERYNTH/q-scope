import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { BackendStatusPanel } from "../components/health/BackendStatusPanel";

function mockFetchResponse(
  body: unknown,
  init: { ok: boolean; status: number },
) {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: init.ok,
      status: init.status,
      statusText: "status",
      json: () => Promise.resolve(body),
    }),
  );
}

describe("BackendStatusPanel", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("shows healthy status when the backend responds ok", async () => {
    mockFetchResponse(
      { status: "ok", database: "reachable", version: "0.1.0" },
      { ok: true, status: 200 },
    );
    render(<BackendStatusPanel />);
    expect(await screen.findByText(/Backend healthy/)).toBeInTheDocument();
  });

  it("shows the problem title when the backend reports an error", async () => {
    mockFetchResponse(
      {
        title: "Database unreachable",
        status: 503,
        error_code: "SERVICE_UNAVAILABLE",
      },
      { ok: false, status: 503 },
    );
    render(<BackendStatusPanel />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Database unreachable",
    );
  });
});
