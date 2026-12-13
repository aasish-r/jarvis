import { useState } from "react";
import { Link } from "react-router-dom";
import { Button, Field, Heading, Input, Text } from "../ui";

const GENERIC_SUCCESS =
  "If that email is registered, we've sent a temporary password.";

interface Props {
  onRequestReset: (email: string) => Promise<string>;
}

export function ForgotPassword({ onRequestReset }: Props) {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!email.trim()) {
      setError("Enter your email address.");
      return;
    }
    setError("");
    setLoading(true);
    try {
      // The result is intentionally not surfaced: the page always shows the
      // same confirmation so it never reveals whether the email is registered.
      await onRequestReset(email);
      setSent(true);
    } catch {
      setError("Something went wrong. Try again.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen bg-bg-page flex items-center justify-center px-4">
      <div className="w-full max-w-sm">
        <Heading as="h1" variant="display" className="text-center mb-8">
          Jarvis
        </Heading>
        {sent ? (
          <>
            <Heading as="h2" variant="section" className="text-center">
              Check your email
            </Heading>
            <Text as="p" variant="muted" className="text-center mt-2">
              {GENERIC_SUCCESS}
            </Text>
          </>
        ) : (
          <>
            <Heading as="h2" variant="section">
              Forgot password
            </Heading>
            <Text as="p" variant="muted" className="mt-1">
              Enter your email and we&apos;ll send you a temporary password.
            </Text>
            <form onSubmit={handleSubmit} className="mt-4 space-y-4">
              <Field label="Email" htmlFor="forgot-email" error={error}>
                <Input
                  id="forgot-email"
                  type="email"
                  autoComplete="email"
                  placeholder="Email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </Field>
              <Button type="submit" fullWidth loading={loading}>
                Send temporary password
              </Button>
            </form>
          </>
        )}
        <p className="text-xs text-text-dim text-center mt-6">
          <Link to="/login" className="text-accent-umber hover:underline">
            Back to sign in
          </Link>
        </p>
      </div>
    </div>
  );
}
