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
import { ConfirmProvider, LoadingText, ToastProvider } from "./ui";
import { ChangePassword } from "./pages/ChangePassword";
import { ForgotPassword } from "./pages/ForgotPassword";
import { Login } from "./pages/Login";
import { Register } from "./pages/Register";
import { HealthProfileProvider } from "./contexts/HealthProfileContext";

// The logged-out auth pages stay in the entry chunk: they are the first paint a
// visitor sees. Every authenticated page is its own chunk, loaded on first
// visit, so a cold load doesn't ship the whole app to render one route.
const Today = lazy(() =>
  import("./pages/Today").then((module) => ({ default: module.Today })),
);
const Journal = lazy(() =>
  import("./pages/Journal").then((module) => ({ default: module.Journal })),
);
const Learnings = lazy(() =>
  import("./pages/Learnings").then((module) => ({ default: module.Learnings })),
);
const Limitations = lazy(() =>
  import("./pages/Limitations").then((module) => ({
    default: module.Limitations,
  })),
);
const Goals = lazy(() =>
  import("./pages/Goals").then((module) => ({ default: module.Goals })),
);
const Notes = lazy(() =>
  import("./pages/Notes").then((module) => ({ default: module.Notes })),
);
const Guidelines = lazy(() =>
  import("./pages/Guidelines").then((module) => ({
    default: module.Guidelines,
  })),
);
const Progress = lazy(() =>
  import("./pages/Progress").then((module) => ({ default: module.Progress })),
);
const Planner = lazy(() =>
  import("./pages/Planner").then((module) => ({ default: module.Planner })),
);
const Tasks = lazy(() => import("./pages/Tasks"));
const Money = lazy(() =>
  import("./pages/Money").then((module) => ({ default: module.Money })),
);
const Settings = lazy(() => import("./pages/Settings"));
const Fitness = lazy(() =>
  import("./pages/Fitness").then((module) => ({ default: module.Fitness })),
);
const MentalHealth = lazy(() =>
  import("./pages/MentalHealth").then((module) => ({
    default: module.MentalHealth,
  })),
);
const WholeHealth = lazy(() =>
  import("./pages/WholeHealth").then((module) => ({
    default: module.WholeHealth,
  })),
);
const HealthAccess = lazy(() =>
  import("./pages/HealthAccess").then((module) => ({
    default: module.HealthAccess,
  })),
);
const HealthVisitBrief = lazy(() =>
  import("./pages/HealthVisitBrief").then((module) => ({
    default: module.HealthVisitBrief,
  })),
);

// Dev-only living style guide. The branch is statically removed in production,
// so the DesignSystem chunk is not shipped.
const DesignSystem = import.meta.env.DEV
  ? lazy(() => import("./pages/DesignSystem"))
  : null;

/** Suspense fallback for a route chunk that is still downloading. */
function RouteFallback() {
  return (
    <div className="flex items-center justify-center py-16">
      <LoadingText />
    </div>
  );
}

function App() {
  const {
    user,
    loading,
    error,
    retry,
    login,
    register,
    logout,
    mustChangePassword,
    requestPasswordReset,
    changePassword,
  } = useAuth();

  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <ConfirmProvider>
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
              <Route
                path="/forgot-password"
                element={
                  user ? (
                    <Navigate to="/" replace />
                  ) : (
                    <ForgotPassword onRequestReset={requestPasswordReset} />
                  )
                }
              />
              <Route
                path="/change-password"
                element={
                  <ProtectedRoute
                    user={user}
                    loading={loading}
                    error={error}
                    onRetry={retry}
                  >
                    <ChangePassword
                      onChangePassword={changePassword}
                      onSignOut={logout}
                    />
                  </ProtectedRoute>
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
              <Route
                element={
                  <ProtectedRoute
                    user={user}
                    loading={loading}
                    error={error}
                    onRetry={retry}
                    mustChangePassword={mustChangePassword}
                  >
                    <AppShell userName={user?.name ?? ""} onLogout={logout} />
                  </ProtectedRoute>
                }
              >
                {/* One Suspense boundary inside the shell, so navigating to a
                    not-yet-loaded page only swaps the page area. */}
                <Route
                  element={
                    <Suspense fallback={<RouteFallback />}>
                      <Outlet />
                    </Suspense>
                  }
                >
                  <Route path="/" element={<Today />} />
                  <Route path="/journal" element={<Journal />} />
                  <Route path="/learnings" element={<Learnings />} />
                  <Route path="/limitations" element={<Limitations />} />
                  <Route path="/goals" element={<Goals />} />
                  <Route path="/notes" element={<Notes />} />
                  <Route path="/guidelines" element={<Guidelines />} />
                  <Route path="/progress" element={<Progress />} />
                  <Route path="/tasks" element={<Tasks />} />
                  <Route path="/money" element={<Money />} />
                  <Route path="/planner" element={<Planner />} />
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
              </Route>
            </Routes>
          </BrowserRouter>
        </ConfirmProvider>
      </ToastProvider>
    </QueryClientProvider>
  );
}

export default App;
