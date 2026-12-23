import { lazy, Suspense, type ReactElement } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { PageFallback } from "./components/PageFallback";
import { Shell } from "./components/Shell";
import { useAuth } from "./lib/auth";
import { AuthPage } from "./pages/AuthPage";
import { Landing } from "./pages/Landing";
import { NotFound } from "./pages/NotFound";

const Dashboard = lazy(() => import("./pages/Dashboard"));
const Scanner = lazy(() => import("./pages/Scanner"));
const Ordonnances = lazy(() => import("./pages/Ordonnances"));
const Ordonnance = lazy(() => import("./pages/Ordonnance"));
const Medications = lazy(() => import("./pages/Medications"));
const Planning = lazy(() => import("./pages/Planning"));
const Alerts = lazy(() => import("./pages/Alerts"));
const Assistant = lazy(() => import("./pages/Assistant"));
const Products = lazy(() => import("./pages/Products"));
const Analyse = lazy(() => import("./pages/Analyse"));
const HealthProfile = lazy(() => import("./pages/HealthProfile"));
const Lab = lazy(() => import("./pages/Lab"));
const SettingsPage = lazy(() => import("./pages/Settings"));

function Private({ children }: { children: ReactElement }) {
  const { user, loading } = useAuth();
  const loc = useLocation();
  if (loading) return <div className="auth"><span className="spinner" aria-label="Chargement" /></div>;
  return user ? children : <Navigate to="/connexion" replace state={{ from: loc.pathname + loc.search }} />;
}

export function App() {
  const { user } = useAuth();
  return (
    <>
      <ErrorBoundary fullPage>
        <Suspense fallback={<div className="auth"><PageFallback /></div>}>
          <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/connexion" element={user ? <Navigate to="/app" replace /> : <AuthPage mode="login" />} />
          <Route path="/inscription" element={user ? <Navigate to="/app" replace /> : <AuthPage mode="register" />} />
          <Route path="/app" element={<Private><Shell /></Private>}>
            <Route index element={<Dashboard />} />
            <Route path="scanner" element={<Scanner />} />
            <Route path="ordonnances" element={<Ordonnances />} />
            <Route path="ordonnances/:id" element={<Ordonnance />} />
            <Route path="medicaments" element={<Medications />} />
            <Route path="planning" element={<Planning />} />
            <Route path="alertes" element={<Alerts />} />
            <Route path="assistant" element={<Assistant />} />
            <Route path="produits" element={<Products />} />
            <Route path="analyse" element={<Analyse />} />
            <Route path="profil-sante" element={<HealthProfile />} />
            <Route path="laboratoire" element={<Lab />} />
            <Route path="parametres" element={<SettingsPage />} />
          </Route>
          <Route path="*" element={<NotFound />} />
          </Routes>
        </Suspense>
      </ErrorBoundary>
    </>
  );
}
