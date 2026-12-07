import { Navigate, Outlet, useLocation } from "react-router";
import { useAuth } from "./authContext";

export function RequireAuth() {
  const { user, checking } = useAuth();
  const location = useLocation();
  if (checking)
    return (
      <p role="status" style={{ padding: 24 }}>
        Loading…
      </p>
    );
  if (!user) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  return <Outlet />;
}
