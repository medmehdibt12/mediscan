import { useEffect, useState } from "react";

const MESSAGES = ["Nous préparons votre photo…", "Nous remettons la feuille droite…", "Nous lisons chaque ligne…", "Nous relisons pour comparer…", "Nous cherchons les noms de médicaments…"];
/** Messages d'attente : ils expliquent ce que fait MediScan, sans prétendre mesurer l'avancement (le serveur ne le communique pas). */
export function Attente() {
  const [i, setI] = useState(0);
  const [long, setLong] = useState(false);
  useEffect(() => { const t = window.setInterval(() => setI((n) => (n < MESSAGES.length - 1 ? n + 1 : 2)), 4000); return () => window.clearInterval(t); }, []);
  useEffect(() => { const t = window.setTimeout(() => setLong(true), 45_000); return () => window.clearTimeout(t); }, []);
  return (
    <div>
      <h3 aria-live="polite">{MESSAGES[i]}</h3>
      <p className="muted small">{long ? "C’est un peu plus long que d’habitude, mais la lecture continue. Gardez cette page ouverte." : "Cela peut prendre une minute. Gardez cette page ouverte."}</p>
    </div>
  );
}
