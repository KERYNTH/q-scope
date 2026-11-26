import { useBackendHealth } from "../../hooks/useBackendHealth";

export function BackendStatusPanel() {
  const backendHealth = useBackendHealth();

  if (backendHealth.status === "loading") {
    return <p role="status">Checking backend…</p>;
  }
  if (backendHealth.status === "unhealthy") {
    return <p role="alert">Backend unavailable: {backendHealth.message}</p>;
  }
  return (
    <p role="status">
      Backend healthy (database {backendHealth.health.database}, version{" "}
      {backendHealth.health.version})
    </p>
  );
}
