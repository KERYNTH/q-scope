import { NavLink, Outlet } from "react-router";
import { useAuth } from "../features/auth/authContext";

export function AppShell() {
  const { user, signOut } = useAuth();
  return (
    <div className="shell">
      <aside className="sidebar">
        <p className="brand">Q-Scope</p>
        <nav aria-label="Main" style={{ display: "contents" }}>
          <NavLink className="nav-link" to="/datasets">
            Datasets
          </NavLink>
        </nav>
        <div className="sidebar-footer">
          <div className="muted" title={user?.email}>
            {user?.email}
          </div>
          <div className="muted">Role: {user?.role}</div>
          <button className="btn" style={{ marginTop: 8 }} onClick={signOut}>
            Sign out
          </button>
        </div>
      </aside>
      <main className="content">
        <Outlet />
      </main>
    </div>
  );
}
