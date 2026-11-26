import { useEffect, useState } from "react";
import { fetchBackendHealth, type HealthResponse } from "../services/apiClient";

export type BackendHealthState =
  | { status: "loading" }
  | { status: "healthy"; health: HealthResponse }
  | { status: "unhealthy"; message: string };

/** Checks backend health once on mount. */
export function useBackendHealth(): BackendHealthState {
  const [state, setState] = useState<BackendHealthState>({ status: "loading" });

  useEffect(() => {
    let isCancelled = false;
    fetchBackendHealth()
      .then((health) => {
        if (!isCancelled) setState({ status: "healthy", health });
      })
      .catch((error: unknown) => {
        if (!isCancelled) {
          const message =
            error instanceof Error ? error.message : "Unknown error";
          setState({ status: "unhealthy", message });
        }
      });
    return () => {
      isCancelled = true;
    };
  }, []);

  return state;
}
