import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

interface Props {
  onLogin: (email: string, password: string) => Promise<void>;
}

export function Login({ onLogin }: Props) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      await onLogin(email, password);
    } catch {
      setError("Invalid credentials");
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-gray-50">
      <form onSubmit={handleSubmit} className="bg-white p-8 rounded-lg shadow-sm w-96 space-y-4">
        <h1 className="text-2xl font-bold text-center">Jarvis</h1>
        <p className="text-sm text-gray-500 text-center">Sign in to your account</p>
        {error && <p className="text-red-500 text-sm text-center">{error}</p>}
        <input
          type="email"
          placeholder="Email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          className="w-full px-3 py-2 border border-gray-300 rounded text-sm"
          required
        />
        <input
          type="password"
          placeholder="Password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          className="w-full px-3 py-2 border border-gray-300 rounded text-sm"
          required
        />
        <button type="submit" className="w-full py-2 bg-blue-600 text-white rounded text-sm hover:bg-blue-700">
          Sign in
        </button>
        <p className="text-sm text-center text-gray-500">
          No account? <Link to="/register" className="text-blue-600 hover:underline">Register</Link>
        </p>
      </form>
    </div>
  );
}