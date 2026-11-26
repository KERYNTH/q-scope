import { BackendStatusPanel } from "./components/health/BackendStatusPanel";

export default function App() {
  return (
    <main style={{ fontFamily: "system-ui, sans-serif", padding: "2rem" }}>
      <h1>Q-Scope</h1>
      <p>Temporal financial network analysis workspace (v0.1 foundation).</p>
      <BackendStatusPanel />
    </main>
  );
}
