import { Navigate } from "react-router-dom";

interface Props {
  user: unknown;
  loading: boolean;
  children: React.ReactNode;
}

export function ProtectedRoute({ user, loading, children }: Props) {
  if (loading)
    return (
      <div className="flex items-center justify-center min-h-screen">
        Loading...
      </div>
    );
  if (!user) return <Navigate to="/login" replace />;
  return <>{children}</>;
}
