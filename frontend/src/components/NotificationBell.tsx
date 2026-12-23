import { AlertTriangle, Bell, ShieldAlert, BellOff, CalendarClock, CheckCheck, FileSearch, Pill, RefreshCw, TimerReset } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { api } from "../lib/api";

interface Notif { key: string; kind: "prise" | "scan" | "alerte" | "allergie" | "traitement"; important: boolean; title: string; message: string; at: string; link: string; scan_id: number | null; read: boolean }
interface Feed { items: Notif[]; unread: number; unread_important: number }

const ICONS = { prise: Pill, scan: FileSearch, alerte: AlertTriangle, allergie: ShieldAlert, traitement: TimerReset } as const;

/** Heure locale du navigateur, sans fuseau : le serveur construit les rappels de prise en heure locale. */
function localNow(): string {
  const d = new Date(), p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:00`;
}

function when(iso: string): string {
  const d = new Date(iso), now = new Date();
  const hm = d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
  const day = new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const diff = Math.round((day - today) / 86400000);
  if (diff === 0) return `Aujourd’hui, ${hm}`;
  if (diff === -1) return `Hier, ${hm}`;
  if (diff === 1) return `Demain, ${hm}`;
  return d.toLocaleDateString("fr-FR", { day: "numeric", month: "short" }) + `, ${hm}`;
}

/** Cloche et panneau de notifications. Tout vient de GET /notifications (données réelles) ; l'état « lu » est enregistré côté serveur. */
export function NotificationBell() {
  const nav = useNavigate();
  const loc = useLocation();
  const [feed, setFeed] = useState<Feed | null>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    try { setFeed(await api.get<Feed>(`/notifications?now=${encodeURIComponent(localNow())}`)); setError(""); }
    catch (e) { setError(e instanceof Error ? e.message : "Erreur"); }
  }, []);

  // au montage, à chaque changement de page, et toutes les minutes (les rappels de prise arrivent avec l'heure)
  useEffect(() => { void load(); }, [load, loc.pathname]);
  useEffect(() => { const t = window.setInterval(() => { if (!document.hidden) void load(); }, 60_000); return () => window.clearInterval(t); }, [load]);

  useEffect(() => {
    if (!open) return;
    void load();
    const away = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open, load]);

  async function markRead(keys?: string[]) {
    // mise à jour immédiate de l'écran, puis confirmation par le serveur (retour arrière si l'appel échoue)
    const before = feed;
    setFeed((f) => f && ({ ...f, items: f.items.map((i) => (!keys || keys.includes(i.key) ? { ...i, read: true } : i)),
      unread: keys ? Math.max(0, f.unread - f.items.filter((i) => keys.includes(i.key) && !i.read).length) : 0,
      unread_important: keys ? f.unread_important - f.items.filter((i) => keys.includes(i.key) && !i.read && i.important).length : 0 }));
    try { await api.post(`/notifications/read?now=${encodeURIComponent(localNow())}`, keys ? { keys } : {}); }
    catch { setFeed(before); setError("Impossible d'enregistrer l'état de lecture."); }
  }

  function openItem(n: Notif) {
    if (!n.read) void markRead([n.key]);
    setOpen(false);
    nav(n.scan_id ? `${n.link}?scan=${n.scan_id}` : n.link);
  }

  const unread = feed?.unread ?? 0;
  return (
    <div className="profile-wrap" ref={box}>
      <button type="button" className={`icon-btn ${feed?.unread_important ? "bell-ring" : ""}`} aria-haspopup="dialog" aria-expanded={open}
        aria-label={unread ? `Notifications : ${unread} non lue${unread > 1 ? "s" : ""}` : "Notifications"} onClick={() => setOpen((o) => !o)}>
        <Bell size={19} />
        {unread > 0 && <span className={`bell-count ${feed?.unread_important ? "" : "calm"}`} aria-hidden="true">{unread > 9 ? "9+" : unread}</span>}
      </button>
      {open && (
        <div className="pop notif-pop" role="dialog" aria-label="Notifications">
          <div className="notif-head">
            <strong>Notifications</strong>
            <button className="btn sm ghost" type="button" disabled={!unread} onClick={() => void markRead()}><CheckCheck size={15} /> Tout marquer comme lu</button>
          </div>
          <div className="notif-list">
            {error && !feed && (
              <div className="notif-empty" role="alert"><p className="small">{error}</p><button className="btn sm" type="button" onClick={() => void load()}><RefreshCw size={14} /> Réessayer</button></div>
            )}
            {!feed && !error && <div className="notif-empty"><span className="spinner" /></div>}
            {feed && feed.items.length === 0 && (
              <div className="notif-empty">
                <BellOff size={26} />
                <p><strong>Rien de nouveau</strong></p>
                <p className="small muted">Les rappels de prise, les scans à relire et les alertes de sécurité apparaîtront ici.</p>
              </div>
            )}
            {feed?.items.map((n) => {
              const Icon = ICONS[n.kind] ?? CalendarClock;
              return (
                <button key={n.key} type="button" className={`notif ${n.read ? "read" : "unread"} ${n.important ? "important" : ""}`} onClick={() => openItem(n)}>
                  <span className="notif-ico"><Icon size={18} /></span>
                  <span className="notif-body">
                    <span className="notif-title">{n.title}{n.important && !n.read && <em>Important</em>}</span>
                    <span className="notif-msg">{n.message}</span>
                    <span className="notif-date">{when(n.at)}</span>
                  </span>
                  {!n.read && <span className="notif-dot" aria-label="Non lue" />}
                </button>
              );
            })}
          </div>
          {error && feed && <p className="small err-text" role="alert" style={{ padding: ".4rem .7rem", margin: 0 }}>{error}</p>}
        </div>
      )}
    </div>
  );
}
