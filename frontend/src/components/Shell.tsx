import { AnimatePresence, motion } from "framer-motion";
import { Bell, CalendarDays, Home, MessageCircle, Package, Pill, ScanLine, Settings } from "lucide-react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { Logo } from "./Art";
import { BellButton } from "./BellButton";
import { Breadcrumbs } from "./Breadcrumbs";
import { UserMenu } from "./UserMenu";

const NAV = [
  { to: "/app", end: true, label: "Aujourd’hui", icon: Home },
  { to: "/app/scanner", label: "Scanner", icon: ScanLine },
  { to: "/app/medicaments", label: "Médicaments", icon: Pill },
  { to: "/app/planning", label: "Planning", icon: CalendarDays },
  { to: "/app/alertes", label: "Alertes", icon: Bell },
  { to: "/app/assistant", label: "Assistant", icon: MessageCircle },
  { to: "/app/produits", label: "Mes produits", icon: Package },
  { to: "/app/parametres", label: "Paramètres", icon: Settings },
];
const MOBILE = ["/app", "/app/scanner", "/app/planning", "/app/alertes", "/app/assistant"];

export function Shell() {
  const loc = useLocation();
  return (
    <div className="shell">
      <aside className="side">
        <NavLink to="/" className="brand"><Logo /><span>Medi<b className="grad-text">Scan</b></span></NavLink>
        <nav aria-label="Navigation principale">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => `navlink ${isActive ? "active" : ""}`}><n.icon size={19} /><span>{n.label}</span></NavLink>
          ))}
        </nav>
        <p className="small faint side-foot">MediScan ne remplace ni un médecin ni un pharmacien.</p>
      </aside>
      <div className="main">
        <header className="topbar">
          <NavLink to="/" className="brand"><Logo size={26} /><span>Medi<b className="grad-text">Scan</b></span></NavLink>
          <Breadcrumbs />
          <div className="top-actions"><BellButton /><UserMenu /></div>
        </header>
        <main className="content">
          <AnimatePresence mode="wait">
            <motion.div key={loc.pathname} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.16 }}>
              <Outlet />
            </motion.div>
          </AnimatePresence>
          <p className="disclaimer small faint">MediScan est une aide à la décision pédagogique : il ne remplace ni un médecin ni un pharmacien. En cas de doute, demandez conseil à un professionnel de santé.</p>
        </main>
      </div>
      <nav className="tabbar" aria-label="Navigation mobile">
        {NAV.filter((n) => MOBILE.includes(n.to)).map((n) => (
          <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => `tab ${isActive ? "active" : ""}`}><n.icon size={21} /><span>{n.label}</span></NavLink>
        ))}
      </nav>
    </div>
  );
}
