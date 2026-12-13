import { useState } from "react";
import { Link } from "react-router-dom";

interface Props {
  onRegister: (email: string, password: string, name: string) => Promise<void>;
}

export function Register({ onRegister }: Props) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      await onRegister(email, password, name);
    } catch {
      setError("Registration failed. Try a different email.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen bg-bg-page flex items-center justify-center px-4">
      <div className="w-full max-w-sm">
        <h1 className="font-serif text-2xl text-text-primary text-center mb-8">
          Jarvis
        </h1>
        <form onSubmit={handleSubmit} className="space-y-4">
          <input
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Your name"
            required
            className="w-full px-3 py-2 bg-bg-card border border-border-default rounded-md text-sm text-text-primary placeholder:text-text-dim focus:outline-none focus:border-border-focus"
          />
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="Email"
            required
            className="w-full px-3 py-2 bg-bg-card border border-border-default rounded-md text-sm text-text-primary placeholder:text-text-dim focus:outline-none focus:border-border-focus"
          />
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Password"
            required
            minLength={6}
            className="w-full px-3 py-2 bg-bg-card border border-border-default rounded-md text-sm text-text-primary placeholder:text-text-dim focus:outline-none focus:border-border-focus"
          />
          {error && <p className="text-xs text-accent-red">{error}</p>}
          <button
            type="submit"
            disabled={loading}
            className="w-full py-2.5 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover disabled:opacity-50"
          >
            {loading ? "Creating account…" : "Create account"}
          </button>
        </form>
        <p className="text-xs text-text-dim text-center mt-6">
          Already have an account?{" "}
          <Link to="/login" className="text-accent-umber hover:underline">
            Sign in
          </Link>
        </p>
      </div>
    </div>
  );
}
