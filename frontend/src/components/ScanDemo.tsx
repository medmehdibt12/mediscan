import { Check, Pause, Play, RotateCcw, ShieldAlert, Sparkles } from "lucide-react";
import { useEffect, useRef, useState } from "react";

/** Démonstration animée (exemple fictif) du parcours : dépôt, lecture ligne par ligne, vérification, confirmation.
 *  Tout est calculé à partir d'une horloge `t` : l'animation se lit, se met en pause et se parcourt comme une vidéo. */
const DURATION = 13;
const clamp = (x: number) => Math.min(1, Math.max(0, x));
const prog = (t: number, a: number, b: number) => clamp((t - a) / (b - a));

const LINES = [
  { text: "Madame Exemple Fictive, 59 ans", at: 1.4 },
  { text: "– AMOXICILLINE 500 mg, 2 gélules matin et soir. QSP 8 jours", at: 2.1, hl: true },
  { text: "– LOSEC 20 mg, 1 gélule le matin pendant 1 mois", at: 3.0 },
  { text: "– LACTIBIANE, 1 sachet le matin pendant 10 jours", at: 3.9 },
];
const CAPTIONS = ["1 · Vous déposez l’ordonnance", "2 · Chaque ligne est lue séparément", "3 · Vous vérifiez ce qui est incertain", "4 · Vous confirmez : rien n’est ajouté sans vous"];

export function ScanDemo() {
  const [t, setT] = useState(0);
  const [playing, setPlaying] = useState(true);
  const raf = useRef(0);
  const [visible, setVisible] = useState(true);
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {                                // l'animation s'arrête quand elle n'est plus à l'écran
    const el = root.current;
    if (!el || typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver(([e]) => setVisible(e.isIntersecting));
    io.observe(el);
    return () => io.disconnect();
  }, []);
  const last = useRef(0);

  useEffect(() => {
    if (!playing || !visible) return;
    last.current = performance.now();
    const tick = (now: number) => {
      raf.current = requestAnimationFrame(tick);
      const dt = (now - last.current) / 1000;
      if (dt < 0.05) return;                       // ~20 mises à jour par seconde : fluide à l'œil, 3 fois moins de calcul
      last.current = now;
      setT((x) => (x + dt) % DURATION);
    };
    raf.current = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf.current);
  }, [playing, visible]);

  const scan = prog(t, 1.2, 4.6);
  const phase = t < 1.2 ? 0 : t < 5.2 ? 1 : t < 9 ? 2 : 3;
  const validated = t > 6.6;
  const picked = t > 8.2;
  const done = t > 10.2;
  const cursor = (() => {                       // pointeur fictif : va sur « valider » puis sur « utiliser »
    if (t < 6) return null;
    if (t < 6.7) return { x: 78, y: 52 + (1 - prog(t, 6, 6.6)) * 16, click: t > 6.5 };
    if (t < 7.6) return { x: 78 - prog(t, 6.9, 7.6) * 6, y: 52 + prog(t, 6.9, 7.6) * 25, click: false };
    if (t < 8.6) return { x: 72, y: 77, click: t > 8.1 };
    return null;
  })();

  return (
    <div ref={root} className="demo glass" role="group" aria-label="Démonstration animée du parcours de scan (exemple fictif)">
      <div className="demo-stage">
        <div className="paper" style={{ opacity: prog(t, 0, 0.8), transform: `translateY(${(1 - prog(t, 0, 0.8)) * 18}px) rotate(-1.2deg)` }}>
          <div className="paper-head"><span className="rx">Rx</span><span className="small">Exemple fictif</span></div>
          {LINES.map((l, i) => {
            const read = t > l.at + 0.2;
            return <div key={i} className={`pl ${l.hl ? "hl" : ""} ${read ? "read" : ""}`}>{l.text}</div>;
          })}
          {t > 1.2 && t < 4.8 && <div className="beam" style={{ top: `${scan * 100}%` }} />}
        </div>

        <div className="results">
          <DemoCard show={t > 2.5} label="Médicament" value="Clamoxyl 500mg" state="ok" text="Reconnu · 97 %" />
          <DemoCard show={t > 3.2} label="Dose" value="2 gélules" state={validated ? "user" : "uncertain"} text={validated ? "Validé par vous" : "Incertain · 75 %"} action={!validated && t > 5.2 ? "✓ valider" : undefined} />
          <DemoCard show={t > 4} label="Durée" value="8 jours" state="ok" text="Reconnu · 97 %" extra="lu dans la marge « QSP 8 jours »" />
          <DemoCard show={t > 4.6} label="Médicament" value={picked ? "Lactibiane" : "—"} state={picked ? "hors_base" : "to_choose"} text={picked ? "Produit non vérifié" : "À choisir"} action={!picked && t > 6.8 ? "Utiliser « LACTIBIANE »" : undefined} />
          <div className={`demo-confirm ${done ? "show" : ""}`}><Check size={18} /> 2 médicaments ajoutés au planning, dont 1 produit non vérifié</div>
        </div>
        {cursor && <div className={`fake-cursor ${cursor.click ? "click" : ""}`} style={{ left: `${cursor.x}%`, top: `${cursor.y}%` }} aria-hidden="true" />}
      </div>

      <div className="demo-bar">
        <button className="btn sm" type="button" onClick={() => setPlaying((p) => !p)} aria-label={playing ? "Pause" : "Lecture"}>{playing ? <Pause size={16} /> : <Play size={16} />}</button>
        <button className="btn sm ghost" type="button" onClick={() => setT(0)} aria-label="Revoir depuis le début"><RotateCcw size={16} /></button>
        <input className="scrub" type="range" min={0} max={DURATION} step={0.05} value={t} aria-label="Position dans la démonstration" onChange={(e) => { setPlaying(false); setT(Number(e.target.value)); }} />
        <span className="demo-cap"><Sparkles size={14} /> {CAPTIONS[phase]}</span>
      </div>
      <p className="demo-note small faint"><ShieldAlert size={14} /> Exemple fictif : aucune donnée réelle. Les couleurs indiquent la fiabilité de chaque lecture, pas une vérification médicale.</p>
    </div>
  );
}

function DemoCard({ show, label, value, state, text, action, extra }: { show: boolean; label: string; value: string; state: string; text: string; action?: string; extra?: string }) {
  return (
    <div className={`dcard ${show ? "show" : ""}`}>
      <div className="row spread"><span className="small muted">{label}</span><span className={`badge ${state}`}>{text}</span></div>
      <div className="dval">{value}</div>
      {extra && <div className="small faint">{extra}</div>}
      {action && <span className="chip small dact">{action}</span>}
    </div>
  );
}
