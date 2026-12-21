import { AnimatePresence, motion } from "framer-motion";
import { Bell, CalendarDays, Home, LogOut, MessageCircle, Package, Pill, ScanLine, Settings } from "lucide-react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { Logo } from "./Art";
import { ThemeToggle } from "./ThemeToggle";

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
  const { user, logout } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  return (
    <div className="shell">
      <aside className="side glass">
        <NavLink to="/" className="brand"><Logo /><span>Medi<b className="grad-text">Scan</b></span></NavLink>
        <nav aria-label="Navigation principale">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => `navlink ${isActive ? "active" : ""}`}><n.icon size={19} /><span>{n.label}</span></NavLink>
          ))}
        </nav>
        <div className="side-foot">
          <div className="who small"><div className="avatar">{(user?.full_name || user?.email || "?").charAt(0).toUpperCase()}</div><span className="ellipsis">{user?.full_name || user?.email}</span></div>
          <div className="row"><ThemeToggle /><button className="btn ghost sm" type="button" onClick={() => { logout(); nav("/"); }}><LogOut size={16} /> Quitter</button></div>
        </div>
      </aside>
      <header className="topbar glass">
        <NavLink to="/" className="brand"><Logo size={28} /><span>Medi<b className="grad-text">Scan</b></span></NavLink>
        <ThemeToggle />
      </header>
      <main className="content">
        <AnimatePresence mode="wait">
          <motion.div key={loc.pathname} initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }} transition={{ duration: 0.22 }}>
            <Outlet />
          </motion.div>
        </AnimatePresence>
        <p className="disclaimer small faint">MediScan est une aide à la décision pédagogique : il ne remplace ni un médecin ni un pharmacien. En cas de doute, demandez conseil à un professionnel de santé.</p>
      </main>
      <nav className="tabbar glass" aria-label="Navigation mobile">
        {NAV.filter((n) => MOBILE.includes(n.to)).map((n) => (
          <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => `tab ${isActive ? "active" : ""}`}><n.icon size={21} /><span>{n.label}</span></NavLink>
        ))}
      </nav>
    </div>
  );
}
