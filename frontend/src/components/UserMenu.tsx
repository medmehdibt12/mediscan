import { Bell, ChevronDown, FileText, FlaskConical, HeartPulse, LogIn, LogOut, Moon, Package, Settings, Sun, User, UserPlus } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { useTheme } from "./ThemeToggle";

/** Menu du profil : compte connecté (profil, paramètres, thème, déconnexion) ou invité (connexion, inscription). */
export function UserMenu() {
  const { user, logout } = useAuth();
  const nav = useNavigate();
  const { theme, toggle } = useTheme();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);

  const name = user?.full_name || user?.email || "Invité";
  const close = () => setOpen(false);
  return (
    <div className="profile-wrap" ref={box}>
      <button className="profile-btn" type="button" aria-haspopup="menu" aria-expanded={open} aria-label="Menu du profil" onClick={() => setOpen((o) => !o)}>
        <span className="avatar">{user ? name.charAt(0).toUpperCase() : <User size={17} />}</span>
        <ChevronDown size={15} aria-hidden="true" />
      </button>
      {open && (
        <div className="pop" role="menu">
          {user ? (
            <>
              <div className="pop-head"><span className="avatar">{name.charAt(0).toUpperCase()}</span>
                <div style={{ minWidth: 0 }}><div className="ellipsis" style={{ fontWeight: 650 }}>{user.full_name || "Mon profil"}</div><div className="ellipsis small muted">{user.email}</div></div></div>
              <Link className="pop-item" role="menuitem" to="/app/parametres" onClick={close}><Settings size={17} /> Profil et paramètres</Link>
              <Link className="pop-item" role="menuitem" to="/app" onClick={close}><User size={17} /> Mon espace</Link>
              <Link className="pop-item" role="menuitem" to="/app/ordonnances" onClick={close}><FileText size={17} /> Mes ordonnances</Link>
              <Link className="pop-item" role="menuitem" to="/app/alertes" onClick={close}><Bell size={17} /> Alertes de sécurité</Link>
              <Link className="pop-item" role="menuitem" to="/app/produits" onClick={close}><Package size={17} /> Mes produits</Link>
              <Link className="pop-item" role="menuitem" to="/app/profil-sante" onClick={close}><HeartPulse size={17} /> Profil de santé</Link>
              <Link className="pop-item" role="menuitem" to="/app/laboratoire" onClick={close}><FlaskConical size={17} /> Laboratoire IA</Link>
              <button className="pop-item" role="menuitem" type="button" onClick={toggle}>{theme === "dark" ? <Sun size={17} /> : <Moon size={17} />} {theme === "dark" ? "Thème clair" : "Thème sombre"}</button>
              <div className="pop-sep" />
              <button className="pop-item" role="menuitem" type="button" onClick={() => { close(); logout(); nav("/"); }}><LogOut size={17} /> Se déconnecter</button>
            </>
          ) : (
            <>
              <Link className="pop-item" role="menuitem" to="/connexion" onClick={close}><LogIn size={17} /> Connexion</Link>
              <Link className="pop-item" role="menuitem" to="/inscription" onClick={close}><UserPlus size={17} /> Créer un compte</Link>
              <div className="pop-sep" />
              <button className="pop-item" role="menuitem" type="button" onClick={toggle}>{theme === "dark" ? <Sun size={17} /> : <Moon size={17} />} {theme === "dark" ? "Thème clair" : "Thème sombre"}</button>
            </>
          )}
        </div>
      )}
    </div>
  );
}
