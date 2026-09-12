import { QueryClientProvider } from "@tanstack/react-query";
import { lazy, Suspense } from "react";
import {
  BrowserRouter,
  Navigate,
  Outlet,
  Route,
  Routes,
} from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { useAuth } from "./hooks/useAuth";
import { queryClient } from "./lib/queryClient";
import { ToastProvider } from "./ui";
import { Fitness } from "./pages/Fitness";
import { HealthVisitBrief } from "./pages/HealthVisitBrief";
import { HealthAccess } from "./pages/HealthAccess";
import { WholeHealth } from "./pages/WholeHealth";
import { HealthProfileProvider } from "./contexts/HealthProfileContext";
import { Goals } from "./pages/Goals";
import { MentalHealth } from "./pages/MentalHealth";
import { Guidelines } from "./pages/Guidelines";
import { Journal } from "./pages/Journal";
import { Learnings } from "./pages/Learnings";
import { Limitations } from "./pages/Limitations";
import { Login } from "./pages/Login";
import { Planner } from "./pages/Planner";
import { SessionResolutionPage } from "./pages/SessionResolutionPage";
import { Progress } from "./pages/Progress";
import { Register } from "./pages/Register";
import { Today } from "./pages/Today";
import Settings from "./pages/Settings";
import Tasks from "./pages/Tasks";

// Dev-only living style guide. The branch is statically removed in production,
// so the DesignSystem chunk is not shipped.
const DesignSystem = import.meta.env.DEV
  ? lazy(() => import("./pages/DesignSystem"))
  : null;

// PROTOTYPE — throwaway chat-first shell mock. Dev-only, unauthenticated.
const PrototypeShell = import.meta.env.DEV
  ? lazy(() =>
      import("./pages/PrototypeShell").then((m) => ({
        default: m.PrototypeShell,
      })),
    )
  : null;

function App() {
  const { user, loading, login, register, logout } = useAuth();

  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <BrowserRouter>
        <Routes>
          <Route
            path="/login"
            element={
              user ? <Navigate to="/" replace /> : <Login onLogin={login} />
            }
          />
          <Route
            path="/register"
            element={
              user ? (
                <Navigate to="/" replace />
              ) : (
                <Register onRegister={register} />
              )
            }
          />
          {DesignSystem ? (
            <Route
              path="/design-system"
              element={
                <Suspense fallback={null}>
                  <DesignSystem />
                </Suspense>
              }
            />
          ) : null}
          {PrototypeShell ? (
            <Route
              path="/prototype/shell"
              element={
                <Suspense fallback={null}>
                  <PrototypeShell />
                </Suspense>
              }
            />
          ) : null}
          <Route
            element={
              <ProtectedRoute user={user} loading={loading}>
                <AppShell userName={user?.name ?? ""} onLogout={logout} />
              </ProtectedRoute>
            }
          >
            <Route path="/" element={<Today />} />
            <Route path="/journal" element={<Journal />} />
            <Route path="/learnings" element={<Learnings />} />
            <Route path="/limitations" element={<Limitations />} />
            <Route path="/goals" element={<Goals />} />
            <Route path="/guidelines" element={<Guidelines />} />
            <Route path="/progress" element={<Progress />} />
            <Route path="/tasks" element={<Tasks />} />
            <Route path="/planner" element={<Planner />} />
            <Route
              path="/planner/sessions/:blockId"
              element={<SessionResolutionPage />}
            />
            <Route
              element={
                <HealthProfileProvider>
                  <Outlet />
                </HealthProfileProvider>
              }
            >
              <Route path="/fitness" element={<Fitness />} />
              <Route path="/mental-health" element={<MentalHealth />} />
              <Route path="/health" element={<WholeHealth />} />
              <Route path="/health/access" element={<HealthAccess />} />
              <Route
                path="/health/visit-brief"
                element={<HealthVisitBrief />}
              />
            </Route>
            <Route path="/settings" element={<Settings />} />
          </Route>
        </Routes>
        </BrowserRouter>
      </ToastProvider>
    </QueryClientProvider>
  );
}

export default App;
