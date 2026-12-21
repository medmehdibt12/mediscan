import { Bell } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import type { Analysis } from "../lib/types";

/** Cloche d'alertes : le nombre vient de l'analyse réelle des médicaments confirmés ; elle sonne une fois si une alerte existe. */
export function BellButton() {
  const [count, setCount] = useState<number | null>(null);
  useEffect(() => {
    let alive = true;
    api.get<Analysis>("/interactions/analysis").then((a) => { if (alive) setCount(a.alertes.length); }).catch(() => { if (alive) setCount(null); });
    return () => { alive = false; };
  }, []);
  return (
    <Link to="/app/alertes" className={`icon-btn ${count ? "bell-ring" : ""}`} aria-label={count ? `Alertes : ${count} à consulter` : "Alertes"}>
      <Bell size={19} />
      {!!count && <span className="bell-count" aria-hidden="true">{count > 9 ? "9+" : count}</span>}
    </Link>
  );
}
