import { Navigate } from "react-router-dom";
import { Button, Card, Heading, LoadingText, Text } from "../ui";

interface Props {
  user: unknown;
  loading: boolean;
  /**
   * Set when the session check failed for a transient reason (network, timeout
   * or 5xx). A retry is offered instead of a redirect to /login, which would
   * throw away a session that is probably still valid.
   */
  error?: string | null;
  onRetry?: () => void;
  mustChangePassword?: boolean;
  children: React.ReactNode;
}

export function ProtectedRoute({
  user,
  loading,
  error = null,
  onRetry,
  mustChangePassword = false,
  children,
}: Props) {
  if (loading)
    return (
      <div className="flex items-center justify-center min-h-screen bg-bg-page">
        <LoadingText />
      </div>
    );
  if (error) {
    return (
      <div className="flex items-center justify-center min-h-screen bg-bg-page px-4">
        <Card padding="lg" className="w-full max-w-sm text-center">
          <Heading as="h1" variant="section" className="text-center">
            {error}
          </Heading>
          <Text as="p" variant="muted" className="mt-2 text-center">
            Check your connection, then try again.
          </Text>
          {onRetry ? (
            <Button variant="gold" className="mt-4" onClick={onRetry}>
              Retry
            </Button>
          ) : null}
        </Card>
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace />;
  // A change-scoped token can reach nothing else: send the user to the one
  // page that can upgrade it before any app shell renders.
  if (mustChangePassword) return <Navigate to="/change-password" replace />;
  return <>{children}</>;
}
