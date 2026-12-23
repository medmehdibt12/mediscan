import { useEffect, useId, useRef, type PointerEvent as PointeurReact } from "react";
import { auRepos, avancer, borner, calme, immobile } from "../lib/mouvement";
import "../styles/lampe.css";

export type Humeur = "calme" | "regarde" | "cache" | "erreur" | "content";
interface Props { on: boolean; onToggle: () => void; humeur?: Humeur; forme?: "suspendue" | "pied"; progression?: number }

const SEUIL_TIRAGE = 14;                   // px : en dessous, un simple clic sur la cordelette suffit aussi

/**
 * Lampe de MediScan : éteinte elle dort, allumée elle éclaire le formulaire et réagit (regard, yeux fermés pendant le mot de passe,
 * lumière orange en cas d'erreur). Elle se balance comme un vrai pendule. On l'allume en touchant l'abat-jour (vrai bouton : Entrée et
 * Espace fonctionnent, état annoncé par aria-pressed) ou en tirant la cordelette. Tout est immobile si l'appareil le demande.
 * `progression` (0 à 1) : avancée de la saisie, pour que le regard suive le texte.
 */
export function Lamp({ on, onToggle, humeur = "calme", forme = "suspendue", progression = 0 }: Props) {
  const id = useId();
  const surPied = forme === "pied";
  const racine = useRef<HTMLDivElement>(null);
  const m = useRef({ p: auRepos(), cible: 0, x: 0, y: 0, vx: 0, vy: 0, tirage: 0, vise: 0, tient: false, y0: 0, raf: 0, avant: 0, surPied });
  m.current.surPied = surPied;
  const lancer = useRef<() => void>(() => undefined);

  useEffect(() => {
    if (calme()) return;
    const s = m.current;
    const image = (n: number) => {
      const dt = s.avant ? (n - s.avant) / 1000 : 1 / 60; s.avant = n;
      s.p = avancer(s.p, s.cible, dt, s.surPied);
      const suivre = Math.min(1, dt * 9);
      s.x += (s.vx - s.x) * suivre; s.y += (s.vy - s.y) * suivre;
      s.tirage += ((s.tient ? s.vise : 0) - s.tirage) * Math.min(1, dt * (s.tient ? 30 : 16));
      const st = racine.current?.style;
      if (st) {
        st.setProperty("--th", `${s.p.angle.toFixed(3)}deg`); st.setProperty("--ph", `${borner(s.p.corde, -34, 34).toFixed(2)}deg`);
        st.setProperty("--lx", `${s.x.toFixed(2)}px`); st.setProperty("--ly", `${s.y.toFixed(2)}px`); st.setProperty("--pull", `${s.tirage.toFixed(1)}px`);
      }
      const fini = !s.tient && immobile(s.p, s.cible) && Math.abs(s.vx - s.x) + Math.abs(s.vy - s.y) + s.tirage < 0.1;
      s.raf = fini ? 0 : requestAnimationFrame(image);          // immobile : plus aucun calcul
    };
    lancer.current = () => { if (!s.raf) { s.avant = 0; s.raf = requestAnimationFrame(image); } };
    let t = 0;
    const brise = () => { s.p.vitesse += (Math.random() < 0.5 ? -1 : 1) * (5 + Math.random() * 6); lancer.current(); t = window.setTimeout(brise, 5000 + Math.random() * 5000); };
    t = window.setTimeout(brise, 6000);
    let c = 0;
    const cligner = () => { racine.current?.classList.add("bl"); window.setTimeout(() => racine.current?.classList.remove("bl"), 120); c = window.setTimeout(cligner, 2300 + Math.random() * 3800); };
    c = window.setTimeout(cligner, 3000);
    return () => { clearTimeout(t); clearTimeout(c); cancelAnimationFrame(s.raf); s.raf = 0; lancer.current = () => undefined; };
  }, []);

  // élan à l'allumage et à l'extinction
  const premier = useRef(true);
  useEffect(() => { if (premier.current) { premier.current = false; return; } m.current.p.vitesse += on ? 58 : 34; lancer.current(); }, [on]);

  // posture selon l'humeur
  useEffect(() => {
    const s = m.current;
    const viser = (x: number, y: number, pente: number) => { s.vx = x; s.vy = y; s.cible = pente; };
    if (!on) viser(0, 0, 0);
    else if (humeur === "regarde") viser(-6 + 13 * borner(progression, 0, 1), 7, 0);
    else if (humeur === "cache") viser(-4, 1, 5);
    else if (humeur === "erreur") viser(0, 2, 0);
    else viser(0, humeur === "content" ? -2 : 0, 0);
    lancer.current();
  }, [on, humeur, progression]);
  useEffect(() => { if (humeur === "erreur") { m.current.p.vitesse += 95; lancer.current(); } }, [humeur]);

  // au repos, elle suit la souris (pas le doigt : il n'y a pas de survol sur un téléphone)
  useEffect(() => {
    if (!on || humeur !== "calme" || calme()) return;
    const suivre = (e: PointerEvent) => {
      const r = racine.current?.getBoundingClientRect();
      if (!r || e.pointerType === "touch") return;
      const z = r.width / 900 || 1, dx = (e.clientX - r.left) / z - 450, dy = (e.clientY - r.top) / z - 206, s = m.current;
      s.vx = borner(dx / 45, -8, 8); s.vy = borner(dy / 55, -5, 8); s.cible = borner(-dx / 220, -2.4, 2.4); lancer.current();
    };
    window.addEventListener("pointermove", suivre, { passive: true });
    return () => window.removeEventListener("pointermove", suivre);
  }, [on, humeur]);

  const prendre = (e: PointeurReact<HTMLDivElement>) => { const s = m.current; s.tient = true; s.y0 = e.clientY; s.vise = 6; e.currentTarget.setPointerCapture?.(e.pointerId); lancer.current(); };
  const tirer = (e: PointeurReact<HTMLDivElement>) => { const s = m.current; if (s.tient) s.vise = borner(6 + e.clientY - s.y0, 0, 46); };
  const relacher = (e: PointeurReact<HTMLDivElement>) => { const s = m.current; if (!s.tient) return; s.tient = false; if (e.clientY - s.y0 > SEUIL_TIRAGE) s.p.vitesse += 24; onToggle(); };

  return (
    <div ref={racine} className={`lp h-${on ? humeur : "dort"} ${surPied ? "pied" : ""}`}>
      <svg viewBox="0 0 900 900" width="900" height="900" aria-hidden="true" style={{ overflow: "visible" }}>
        <defs>
        <linearGradient id={`${id}co`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" style={{ stopColor: "var(--l2)", stopOpacity: ".55" }} /><stop offset=".5" style={{ stopColor: "var(--l3)", stopOpacity: ".2" }} /><stop offset="1" style={{ stopColor: "var(--l3)", stopOpacity: "0" }} /></linearGradient>
        <radialGradient id={`${id}ha`}><stop offset="0" style={{ stopColor: "var(--l2)", stopOpacity: ".75" }} /><stop offset=".45" style={{ stopColor: "var(--l3)", stopOpacity: ".26" }} /><stop offset="1" style={{ stopColor: "var(--l3)", stopOpacity: "0" }} /></radialGradient>
        <radialGradient id={`${id}bu`} cx=".42" cy=".32" r=".8"><stop offset="0" style={{ stopColor: "#FFFFFF" }} /><stop offset=".55" style={{ stopColor: "var(--l1)" }} /><stop offset="1" style={{ stopColor: "var(--l2)" }} /></radialGradient>
        <radialGradient id={`${id}of`} cx=".4" cy=".3" r=".9"><stop offset="0" stopColor="#8FB0CF" /><stop offset="1" stopColor="#3F6690" /></radialGradient>
        <linearGradient id={`${id}do`} x1="0" y1="0" x2="1" y2="0"><stop offset="0" stopColor="#17375F" /><stop offset=".32" stopColor="#3C71AE" /><stop offset=".6" stopColor="#234C7F" /><stop offset="1" stopColor="#122C4F" /></linearGradient>
        <radialGradient id={`${id}un`}><stop offset="0" style={{ stopColor: "#FFFFFF" }} /><stop offset=".6" style={{ stopColor: "var(--l2)" }} /><stop offset="1" style={{ stopColor: "var(--l3)" }} /></radialGradient>
        <filter id={`${id}fl`} x="-20%" y="-10%" width="140%" height="120%"><feGaussianBlur stdDeviation="14" /></filter>
        </defs>
        <g className="mv">
        <g style={{ display: surPied ? "inline" : "none" }}><path d="M450 200V842" stroke="#2F5C90" strokeWidth="10" strokeLinecap="round" /><path d="M447 200V842" stroke="#5E8FC4" strokeWidth="2" opacity=".7" /><ellipse cx="450" cy="850" rx="96" ry="15" fill="#17375F" /><ellipse cx="450" cy="845" rx="96" ry="14" fill="#2B5587" /><ellipse className="floor" cx="450" cy="844" rx="80" ry="9" style={{ fill: "var(--l3)" }} opacity=".35" /></g>
        <g className="swing">
        <path className="cone" d="M352 186L170 900H730L548 186z" fill={`url(#${id}co)`} filter={`url(#${id}fl)`} />
        <g className="motes" style={{ fill: "var(--l1)" }}><circle className="mote" cx="380" cy="420" r="2.5" /><circle className="mote" cx="520" cy="360" r="2" style={{ animationDelay: "-2s" }} /><circle className="mote" cx="450" cy="500" r="3" style={{ animationDelay: "-4s" }} /><circle className="mote" cx="330" cy="620" r="2" style={{ animationDelay: "-5.5s" }} /><circle className="mote" cx="570" cy="580" r="2.6" style={{ animationDelay: "-7s" }} /><circle className="mote" cx="480" cy="300" r="1.8" style={{ animationDelay: "-8s" }} /></g>
        <circle className="halo" cx="450" cy="206" r="170" fill={`url(#${id}ha)`} />
        <g style={{ display: surPied ? "none" : "inline" }}><path d="M450 -60V64" stroke="#4E7FB4" strokeWidth="4" /></g>
        <rect x="432" y="58" width="36" height="24" rx="8" fill="#3C71AE" /><rect x="432" y="72" width="36" height="5" fill="#3FD0C6" />
        <path d="M340 178C340 114 388 78 450 78s110 36 110 100z" fill={`url(#${id}do)`} />
        <path d="M366 150c8-28 28-46 54-54" stroke="#9CC4EC" strokeWidth="7" strokeLinecap="round" fill="none" opacity=".55" />
        <path className="croix" d="M450 110v36M432 128h36" style={{ stroke: "var(--l3)" }} strokeWidth="10" strokeLinecap="round" />
        <ellipse cx="450" cy="178" rx="110" ry="19" fill="#0E2747" />
        <ellipse className="under-on" cx="450" cy="178" rx="110" ry="19" fill={`url(#${id}un)`} />
        <ellipse cx="450" cy="178" rx="110" ry="19" fill="none" stroke="#3FD0C6" strokeWidth="3.5" />
        <g className="bulbe"><circle cx="450" cy="206" r="43" fill={`url(#${id}of)`} /><circle className="bulb-on" cx="450" cy="206" r="43" fill={`url(#${id}bu)`} />
        <ellipse cx="434" cy="184" rx="10" ry="6" fill="#FFFFFF" opacity=".7" transform="rotate(-28 434 184)" />
        <g className="look">
        <g className="f f-o"><g className="eo"><ellipse cx="435" cy="208" rx="5.2" ry="8" fill="#0B1F3A" /><ellipse cx="465" cy="208" rx="5.2" ry="8" fill="#0B1F3A" /><circle cx="436.8" cy="204.8" r="1.9" fill="#fff" /><circle cx="466.8" cy="204.8" r="1.9" fill="#fff" /></g></g>
        <path className="f f-c" d="M428 207c4 5 10 5 14 0M458 207c4 5 10 5 14 0" stroke="#0B1F3A" strokeWidth="3.6" strokeLinecap="round" fill="none" />
        <path className="f f-h" d="M427 211c4-8 12-8 16 0M457 211c4-8 12-8 16 0" stroke="#0B1F3A" strokeWidth="3.8" strokeLinecap="round" fill="none" />
        <path className="f bro" d="M426 197l13-5M474 197l-13-5" stroke="#0B1F3A" strokeWidth="3.2" strokeLinecap="round" />
        <path className="f m-s" d="M442 223c5 5 11 5 16 0" stroke="#0B1F3A" strokeWidth="3.2" strokeLinecap="round" fill="none" />
        <path className="f m-h" d="M439 220c4 12 18 12 22 0z" fill="#0B1F3A" />
        <path className="f m-e" d="M443 226c4-4 10-4 14 0" stroke="#0B1F3A" strokeWidth="3.2" strokeLinecap="round" fill="none" />
        <path className="f m-p" d="M446 223h8" stroke="#0B1F3A" strokeWidth="3.2" strokeLinecap="round" />
        <g className="f joue"><ellipse cx="424" cy="219" rx="6" ry="3.6" fill="#F08A7A" opacity=".55" /><ellipse cx="476" cy="219" rx="6" ry="3.6" fill="#F08A7A" opacity=".55" /></g>
        </g></g>
        <g className="coeur" style={{ transformOrigin: "450px 200px", stroke: "var(--l1)" }} strokeWidth="5" strokeLinecap="round"><path d="M330 236l-26 14M570 236l26 14M352 288l-18 24M548 288l18 24M450 290v30" /></g>
        <g className="cord"><path className="rope" d="M541 180v60" stroke="#8FB9E2" strokeWidth="2.6" /><g className="knob"><rect x="533" y="238" width="16" height="32" rx="8" fill="#F3FAFC" /><path d="M533 254v-8a8 8 0 0116 0v8z" fill="#3FD0C6" /><path d="M537.5 246v5" stroke="#FFFFFF" strokeWidth="2.4" strokeLinecap="round" /></g></g>
        </g>
        </g>
      </svg>
      <button type="button" className="lp-dome" aria-pressed={on} aria-label={on ? "Éteindre la lampe et masquer le formulaire" : "Allumer la lampe pour afficher le formulaire de connexion"} onClick={onToggle} />
      <div className="lp-corde" role="presentation" data-testid="lamp-cord" onPointerDown={prendre} onPointerMove={tirer} onPointerUp={relacher} onPointerCancel={() => { m.current.tient = false; }} />
    </div>
  );
}
