import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { session } from "../api/client";
import { server } from "./server";

beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
afterEach(() => {
  cleanup();
  server.resetHandlers();
  session.set(null);
  window.history.pushState({}, "", "/");
});
afterAll(() => server.close());
