import { motion } from "framer-motion";
import { useRef } from "react";
import { MiniCapsule } from "./Medical";

interface Props { on: boolean; onToggle: () => void }

/**
 * Lampe suspendue de pharmacie. Elle s'allume en cliquant sur l'abat-jour ou en tirant la cordelette (glisser vers le bas,
 * ou simple clic). L'abat-jour est un vrai bouton : Entrée ou Espace fonctionnent au clavier et l'état est annoncé (aria-pressed).
 */
export function Lamp({ on, onToggle }: Props) {
  const dragged = useRef(false);
  return (
    <div className={`lamp ${on ? "on" : "off"}`}>
      <svg className="lamp-svg" viewBox="0 0 260 150" aria-hidden="true">
        <defs>
          <linearGradient id="lamp-shade" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0" stopColor="#cfe4f3" /><stop offset=".45" stopColor="#ffffff" /><stop offset="1" stopColor="#b9d6ea" />
          </linearGradient>
          <radialGradient id="lamp-glow" cx=".5" cy=".5" r=".5">
            <stop offset="0" stopColor="#fff6c9" stopOpacity="1" /><stop offset=".55" stopColor="#ffe9a0" stopOpacity=".5" /><stop offset="1" stopColor="#ffe9a0" stopOpacity="0" />
          </radialGradient>
        </defs>
        <line x1="130" y1="0" x2="130" y2="32" stroke="#8aa0b3" strokeWidth="2.2" />
        <rect x="119" y="30" width="22" height="13" rx="4" fill="#4a5f73" />
        <circle className="lamp-glow" cx="130" cy="112" r="62" fill="url(#lamp-glow)" />
        <path className="lamp-shade" d="M66 104C66 66 96 42 130 42s64 24 64 62z" fill="url(#lamp-shade)" stroke="#0b6bb5" strokeWidth="3" strokeLinejoin="round" />
        <path d="M118 74h24M130 62v24" stroke="#0e7c8b" strokeWidth="5" strokeLinecap="round" opacity=".85" />
        <rect x="58" y="101" width="144" height="8" rx="4" fill="#0b6bb5" />
        <ellipse className="lamp-bulb" cx="130" cy="116" rx="13" ry="11" />
      </svg>
      <button type="button" className="lamp-hit" aria-pressed={on} aria-label={on ? "Éteindre la lampe et masquer le formulaire" : "Allumer la lampe pour afficher le formulaire de connexion"} onClick={onToggle} />
      <motion.div
        className="lamp-cord"
        drag="y" dragConstraints={{ top: 0, bottom: 20 }} dragElastic={0.25} dragSnapToOrigin dragMomentum={false}
        onPointerDown={() => { dragged.current = false; }}
        onDragStart={() => { dragged.current = true; }}
        onDragEnd={(_, info) => { if (info.offset.y > 10) onToggle(); }}
        onClick={() => { if (!dragged.current) onToggle(); }}
        data-testid="lamp-cord"
        role="presentation"
      >
        <span className="cord-line" /><span className="cord-knob"><MiniCapsule /></span>
      </motion.div>
    </div>
  );
}
