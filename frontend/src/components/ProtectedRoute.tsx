import { Navigate } from "react-router-dom";

interface Props {
  user: unknown;
  loading: boolean;
  mustChangePassword?: boolean;
  children: React.ReactNode;
}

export function ProtectedRoute({
  user,
  loading,
  mustChangePassword = false,
  children,
}: Props) {
  if (loading)
    return (
      <div className="flex items-center justify-center min-h-screen">
        Loading...
      </div>
    );
  if (!user) return <Navigate to="/login" replace />;
  // A change-scoped token can reach nothing else: send the user to the one
  // page that can upgrade it before any app shell renders.
  if (mustChangePassword) return <Navigate to="/change-password" replace />;
  return <>{children}</>;
}
