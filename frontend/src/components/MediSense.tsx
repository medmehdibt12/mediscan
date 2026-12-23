import { useEffect, useId, useRef, useState } from "react";
import { calme } from "../lib/mouvement";
import "../styles/medisense.css";

export type Pose = "repos" | "bonjour" | "sourire" | "clin" | "ecoute" | "reflexion" | "reponse" | "verifier";

interface Props { pose?: Pose; size?: number | string; accueil?: boolean; className?: string }

const hasard = (a: number, b: number) => a + Math.random() * (b - a);

/**
 * MediSense, l'assistante virtuelle de MediScan (une IA, jamais présentée comme un médecin).
 * `accueil` : au premier affichage, elle salue de la main, sourit, fait un clin d'œil puis revient à `pose`.
 * Clignements, regards et clins d'œil surviennent à intervalles irréguliers ; rien ne bouge si l'appareil demande moins d'animations.
 */
export function MediSense({ pose = "repos", size = 120, accueil = false, className = "" }: Props) {
  const id = useId();
  const svg = useRef<SVGSVGElement>(null);
  const [suite, setSuite] = useState<Pose | null>(null);

  useEffect(() => {
    if (!accueil || calme()) return;
    setSuite("bonjour");
    const t = [window.setTimeout(() => setSuite("clin"), 2900), window.setTimeout(() => setSuite("sourire"), 3500), window.setTimeout(() => setSuite(null), 4600)];
    return () => { t.forEach(clearTimeout); setSuite(null); };
  }, [accueil]);

  useEffect(() => {
    if (calme()) return;
    const t = new Set<number>();
    const apres = (ms: number, f: () => void) => { const n = window.setTimeout(() => { t.delete(n); f(); }, ms); t.add(n); };
    const classe = (nom: string, ms: number) => { svg.current?.classList.add(nom); apres(ms, () => svg.current?.classList.remove(nom)); };
    const auRepos = () => svg.current?.classList.contains("p-repos") ?? false;
    const cligner = () => { classe("bl", 120); if (Math.random() < 0.18) apres(260, () => classe("bl", 110)); apres(hasard(2400, 6200), cligner); };
    const regarder = () => { if (auRepos()) classe(Math.random() < 0.5 ? "gl" : "gr", hasard(700, 1500)); apres(hasard(6000, 13000), regarder); };
    const clin = () => { if (auRepos()) classe("wk", 520); apres(hasard(28000, 55000), clin); };
    apres(hasard(1200, 2600), cligner); apres(hasard(5000, 9000), regarder); apres(hasard(24000, 40000), clin);
    return () => t.forEach(clearTimeout);
  }, []);

  const p = suite ?? pose;
  return (
    <svg ref={svg} className={`ms p-${p === "clin" ? "sourire wk" : p} ${className}`} viewBox="0 0 240 240" width={size} height={size} role="img" aria-label="MediSense, assistante virtuelle">
      <defs>
      <linearGradient id={`${id}bg`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#DDF3F2" /><stop offset="1" stopColor="#A9DEDC" /></linearGradient>
      <linearGradient id={`${id}sk`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#F2C6A2" /><stop offset="1" stopColor="#E4AA82" /></linearGradient>
      <linearGradient id={`${id}hr`} x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#3B3350" /><stop offset="1" stopColor="#1D1A2C" /></linearGradient>
      <linearGradient id={`${id}ct`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#FFFFFF" /><stop offset="1" stopColor="#DCE8EF" /></linearGradient>
      <clipPath id={`${id}cl`}><circle cx="120" cy="120" r="104" /></clipPath>
      <clipPath id={`${id}pp`}><path d="M120 -20H290V170H211.200A104 104 0 0 1 120 224z" /></clipPath>
      </defs>
      <circle cx="120" cy="120" r="104" fill={`url(#${id}bg)`} />
      <g className="ring" fill="none" strokeLinecap="round"><circle cx="120" cy="120" r="112" stroke="#12A7A5" strokeWidth="4" strokeDasharray="150 42 60 42 200 210" /><circle cx="232" cy="120" r="5" fill="#12A7A5" /></g>
      <g clipPath={`url(#${id}cl)`}>
      <g className="head t"><path d="M62 112c-4-48 24-76 60-76s62 27 57 77c-2 21 4 34 2 48-2 12-14 18-28 16H88c-15 2-27-4-29-16-2-14 5-28 3-49z" fill={`url(#${id}hr)`} /></g>
      <path d="M26 240c2-38 22-56 58-62l36 14 36-14c36 6 56 24 58 62z" fill={`url(#${id}ct)`} />
      <path d="M102 150h36v30c0 10-36 10-36 0z" fill="#D99B73" />
      <path d="M94 176l26 34 26-34c-8 8-44 8-52 0z" fill="#0B7F86" />
      <path d="M92 174l-14 8 14 26 28 30v-26zM148 174l14 8-14 26-28 30v-26z" fill="#FFFFFF" stroke="#C3D5DF" strokeWidth="2" strokeLinejoin="round" />
      <g transform="translate(76 208)"><circle r="11" fill="#0B1F3A" /><path d="M-6-3H6c0 5-2.6 7-6 7S-6 2-6-3zM0 4v4M-3.5 8h7" stroke="#6FE0D6" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" fill="none" /></g>
      <g className="head t">
      <ellipse cx="74" cy="119" rx="8" ry="11" fill="#E4AA82" /><ellipse cx="166" cy="119" rx="8" ry="11" fill="#E4AA82" />
      <path d="M76 104c0-32 18-46 44-46s44 14 44 46c0 34-18 60-44 60s-44-26-44-60z" fill={`url(#${id}sk)`} />
      <path d="M72 112c-2-36 18-58 50-58 30 0 48 20 46 56-6-6-10-16-12-26-16 8-40 8-56-2-8 8-22 12-28 30z" fill={`url(#${id}hr)`} />
      <path d="M92 66c10-8 24-11 38-8" stroke="#6A5F86" strokeWidth="4" strokeLinecap="round" fill="none" opacity=".7" />
      <ellipse cx="88" cy="134" rx="8" ry="5" fill="#E98F72" opacity=".38" /><ellipse cx="152" cy="134" rx="8" ry="5" fill="#E98F72" opacity=".38" />
      <g className="look">
      <g className="eye el"><ellipse cx="101" cy="114" rx="6.4" ry="8.4" fill="#1D1A2C" /><circle cx="103.4" cy="110.6" r="2.4" fill="#fff" /></g>
      <g className="eye er"><g className="open o"><ellipse cx="139" cy="114" rx="6.4" ry="8.4" fill="#1D1A2C" /><circle cx="141.4" cy="110.6" r="2.4" fill="#fff" /></g></g>
      </g>
      <path className="arc arcr o" d="M131 117c4-5 12-5 16 0" stroke="#1D1A2C" strokeWidth="3.6" strokeLinecap="round" fill="none" />
      <path className="bro bro-l t" d="M91 96c5-4 13-5 19-2" stroke="#2A2540" strokeWidth="3.4" strokeLinecap="round" fill="none" />
      <path className="bro bro-r t" d="M130 94c6-3 14-2 19 2" stroke="#2A2540" strokeWidth="3.4" strokeLinecap="round" fill="none" />
      <g fill="none" stroke="#0B1F3A" strokeWidth="3"><circle cx="101" cy="114" r="15.5" /><circle cx="139" cy="114" r="15.5" /><path d="M116.500 112c2-2 5-2 7 0" /></g>
      <path d="M119 122c-2 5-1 7 3 7" stroke="#C98760" strokeWidth="2.6" strokeLinecap="round" fill="none" />
      <path className="m m1 o" d="M108 140c7 7 17 7 24 0" stroke="#8E3B3B" strokeWidth="3.2" strokeLinecap="round" fill="none" />
      <g className="m m2 o"><path d="M104 137c5 16 27 16 32 0z" fill="#8E3B3B" /><path d="M107.500 139h25c-2 4-23 4-25 0z" fill="#fff" /><path d="M112 147.500c4-2.5 12-2.5 16 0-4 3-12 3-16 0z" fill="#E98F72" /></g>
      <path className="m m3 o" d="M113 142.500c4-1 9-1 13-1.5" stroke="#8E3B3B" strokeWidth="3.2" strokeLinecap="round" fill="none" />
      <g className="m m4 o"><g className="mtalk"><path d="M108 140c4-4 20-4 24 0-2 9-22 9-24 0z" fill="#8E3B3B" /><path d="M111 139.500c5-2 13-2 18 0-3 2.5-15 2.5-18 0z" fill="#fff" /></g></g>
      <path className="m m5 o" d="M110 142.500c6-1.5 14-1.5 20 0" stroke="#8E3B3B" strokeWidth="3.2" strokeLinecap="round" fill="none" />
      </g>
      <g className="chin t">
      <path d="M136 250l4-52h28l10 52z" fill={`url(#${id}ct)`} stroke="#C3D5DF" strokeWidth="2" />
      <path d="M139 200h30v-8h-30z" fill="#0B7F86" />
      <path d="M140 193c-4-10-3-20 5-23l14-1c8 1 11 8 9 24z" fill={`url(#${id}sk)`} stroke="#CF9168" strokeWidth="1.6" />
      <path d="M147 176l-5-20" stroke="#CF9168" strokeWidth="11.5" strokeLinecap="round" /><path d="M147 177l-5-21" stroke="#EDBB95" strokeWidth="8.8" strokeLinecap="round" />
      <path d="M145 180h15M146 187h14" stroke="#CF9168" strokeWidth="1.6" strokeLinecap="round" />
      </g>
      </g>
      <g clipPath={`url(#${id}pp)`}><g className="arm t"><g className="fore">
      <path d="M168 290l7-114h26l9 114z" fill={`url(#${id}ct)`} stroke="#C3D5DF" strokeWidth="2" />
      <path d="M174 178h28v-9h-28z" fill="#0B7F86" />
      <g strokeLinecap="round" fill="none"><g stroke="#CF9168" strokeWidth="10.4"><path d="M179 150l-5-20M186.500 146l-1.5-24M194 147l3-22M200 152l7-17M178 160l-11-10" /></g></g>
      <path d="M174 170c-3-10-2-20 3-24 6-4 18-4 24 1 4 5 4 15 1 23z" fill="#EDBB95" stroke="#CF9168" strokeWidth="1.6" />
      <g stroke="#EDBB95" strokeWidth="7.8" strokeLinecap="round" fill="none"><path d="M179 152l-5-22M186.500 150l-1.5-28M194 150l3-25M200 154l7-19M179 161l-12-11" /></g>
      <path d="M181 160c5 4 11 4 16 0" stroke="#CF9168" strokeWidth="1.6" strokeLinecap="round" fill="none" />
      </g></g></g>
      <g><circle className="dot" cx="186" cy="52" r="5" fill="#3FD0C6" /><circle className="dot" cx="202" cy="42" r="6" fill="#3FD0C6" style={{ animationDelay: ".18s" }} /><circle className="dot" cx="220" cy="30" r="7" fill="#3FD0C6" style={{ animationDelay: ".36s" }} /></g>
      <g className="badge t"><circle cx="198" cy="66" r="19" fill="#FFB454" stroke="#FFFFFF" strokeWidth="4" /><path d="M198 56v12" stroke="#3A2200" strokeWidth="5" strokeLinecap="round" /><circle cx="198" cy="76" r="2.9" fill="#3A2200" /></g>
    </svg>
  );
}
