import { Suspense } from "react";
import { Bell, CalendarDays, FileText, FlaskConical, HeartPulse, Home, MessageCircle, Microscope, Package, Pill, ScanLine, Settings } from "lucide-react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { Marque } from "./Art";
import { NotificationBell } from "./NotificationBell";
import { Breadcrumbs } from "./Breadcrumbs";
import { RouteBoundary } from "./ErrorBoundary";
import { PageFallback } from "./PageFallback";
import { UserMenu } from "./UserMenu";

const NAV = [
  { to: "/app", end: true, label: "Accueil", icon: Home },
  { to: "/app/scanner", label: "Scanner", icon: ScanLine },
  { to: "/app/ordonnances", label: "Mes ordonnances", icon: FileText },
  { to: "/app/medicaments", label: "Mes médicaments", court: "Médicaments", icon: Pill },
  { to: "/app/planning", label: "Mes prises", icon: CalendarDays },
  { to: "/app/alertes", label: "Alertes", icon: Bell },
  { to: "/app/assistant", label: "MediSense", icon: MessageCircle },
];
const PLUS = [
  { to: "/app/analyse", label: "Comparer des médicaments", icon: Microscope },
  { to: "/app/produits", label: "Mes produits", icon: Package },
  { to: "/app/profil-sante", label: "Profil de santé", icon: HeartPulse },
  { to: "/app/laboratoire", label: "Laboratoire IA", icon: FlaskConical },
  { to: "/app/parametres", label: "Paramètres", icon: Settings },
];
// 5 onglets au maximum sur mobile ; Alertes passe par la cloche, le groupe « Plus » par le menu du profil
const MOBILE = ["/app", "/app/scanner", "/app/medicaments", "/app/planning", "/app/assistant"];

function Lien({ n }: { n: (typeof NAV)[number] | (typeof PLUS)[number] }) {
  return <NavLink to={n.to} end={"end" in n ? n.end : undefined} className={({ isActive }) => `navlink ${isActive ? "active" : ""}`}><n.icon size={19} /><span>{n.label}</span></NavLink>;
}

export function Shell() {
  const loc = useLocation();
  return (
    <div className="shell">
      <aside className="side">
        <NavLink to="/" className="brand"><Marque size={38} surSombre /></NavLink>
        <nav aria-label="Navigation principale">
          {NAV.map((n) => <Lien key={n.to} n={n} />)}
          <p className="nav-titre">Plus</p>
          {PLUS.map((n) => <Lien key={n.to} n={n} />)}
        </nav>
        <p className="small faint side-foot">MediScan ne remplace ni un médecin ni un pharmacien.</p>
      </aside>
      <div className="main">
        <header className="topbar">
          <NavLink to="/" className="brand"><Marque size={30} /></NavLink>
          <Breadcrumbs />
          <div className="top-actions"><NotificationBell /><UserMenu /></div>
        </header>
        <main className="content">
          <RouteBoundary>
            <Suspense fallback={<PageFallback />}>
              <div key={loc.pathname} className="page-in"><Outlet /></div>
            </Suspense>
          </RouteBoundary>
          <p className="disclaimer small faint">MediScan est une aide à la décision pédagogique : il ne remplace ni un médecin ni un pharmacien. En cas de doute, demandez conseil à un professionnel de santé.</p>
        </main>
      </div>
      <nav className="tabbar" aria-label="Navigation mobile">
        {NAV.filter((n) => MOBILE.includes(n.to)).map((n) => (
          <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => `tab ${isActive ? "active" : ""}`}><n.icon size={21} /><span>{n.court ?? n.label}</span></NavLink>
        ))}
      </nav>
    </div>
  );
}
