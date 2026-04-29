import { Link, Outlet, useLocation } from "react-router-dom";

interface Props {
  userName: string;
  onLogout: () => void;
}

const navItems = [
  { path: "/", label: "Dashboard" },
  { path: "/journal", label: "Journal" },
  { path: "/goals", label: "Goals" },
];

export function AppLayout({ userName, onLogout }: Props) {
  const location = useLocation();

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="bg-white border-b border-gray-200 px-6 py-3 flex items-center justify-between">
        <h1 className="text-xl font-bold text-gray-900">Jarvis</h1>
        <div className="flex items-center gap-4">
          <span className="text-sm text-gray-600">{userName}</span>
          <button onClick={onLogout} className="text-sm text-gray-500 hover:text-gray-700">
            Logout
          </button>
        </div>
      </header>
      <div className="flex">
        <nav className="w-48 bg-white border-r border-gray-200 min-h-[calc(100vh-52px)] p-4">
          {navItems.map((item) => (
            <Link
              key={item.path}
              to={item.path}
              className={`block px-3 py-2 rounded text-sm ${
                location.pathname === item.path
                  ? "bg-blue-50 text-blue-700 font-medium"
                  : "text-gray-600 hover:bg-gray-50"
              }`}
            >
              {item.label}
            </Link>
          ))}
        </nav>
        <main className="flex-1 p-6">
          <Outlet />
        </main>
        <aside className="w-72 bg-white border-l border-gray-200 min-h-[calc(100vh-52px)] p-4">
          <h2 className="text-sm font-semibold text-gray-500 uppercase tracking-wide mb-4">
            Review
          </h2>
          <p className="text-sm text-gray-400">No pending items</p>
        </aside>
      </div>
    </div>
  );
}