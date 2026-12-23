import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, HelpCircle, Trash2 } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useToast } from "./toast";

/** Fenêtre de confirmation de MediScan : remplace partout les fenêtres natives du navigateur (« localhost indique… »). */
export interface Demande {
  titre: string;
  /** Ce qui est concerné, affiché en évidence : nom du médicament, titre de la conversation… */
  cible?: string;
  detail?: ReactNode;
  confirmer: string;
  annuler?: string;
  ton?: "danger" | "question";
  /** Mot à recopier avant de pouvoir confirmer (suppression du compte). */
  recopier?: string;
  /** Action lancée à la confirmation : la fenêtre reste ouverte pendant l'attente et affiche l'erreur si elle échoue. */
  action?: () => Promise<unknown>;
  succes?: string;
}
type Etat = Demande & { id: number };
const Ctx = createContext<(d: Demande) => Promise<boolean>>(() => Promise.resolve(false));
/** `await confirmer({...})` : vrai si l'utilisateur a confirmé et que l'action, s'il y en a une, a réussi. */
export const useConfirmer = () => useContext(Ctx);

export function ConfirmerProvider({ children }: { children: ReactNode }) {
  const toast = useToast();
  const [d, setD] = useState<Etat | null>(null);
  const reponse = useRef<(ok: boolean) => void>(() => undefined);
  const retour = useRef<HTMLElement | null>(null);
  const n = useRef(0);

  const demander = useCallback((demande: Demande) => new Promise<boolean>((resolve) => {
    reponse.current(false);                                   // une seule fenêtre à la fois
    reponse.current = resolve;
    retour.current = document.activeElement as HTMLElement | null;
    setD({ ...demande, id: ++n.current });
  }), []);
  const fermer = useCallback((ok: boolean) => {
    reponse.current(ok); reponse.current = () => undefined; setD(null);
    window.setTimeout(() => { if (retour.current?.isConnected) retour.current.focus(); }, 0);
  }, []);

  return (
    <Ctx.Provider value={demander}>
      {children}
      {createPortal(<AnimatePresence>{d && <Fenetre key={d.id} d={d} fermer={fermer} reussi={(m) => toast(m, "ok")} />}</AnimatePresence>, document.body)}
    </Ctx.Provider>
  );
}

function Fenetre({ d, fermer, reussi }: { d: Etat; fermer: (ok: boolean) => void; reussi: (m: string) => void }) {
  const [enCours, setEnCours] = useState(false);
  const [erreur, setErreur] = useState("");
  const [mot, setMot] = useState("");
  const boite = useRef<HTMLDivElement>(null);
  const annuler = useRef<HTMLButtonElement>(null);
  const id = useId();
  const danger = d.ton !== "question";
  useEffect(() => {
    annuler.current?.focus();                                 // le choix sans risque est sélectionné d'avance
    const avant = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = avant; };
  }, []);

  async function valider() {
    if (!d.action) { fermer(true); return; }
    setEnCours(true); setErreur("");
    try { await d.action(); if (d.succes) reussi(d.succes); fermer(true); }
    catch (e) { setErreur(e instanceof Error ? e.message : "L’action n’a pas abouti. Réessayez."); setEnCours(false); }
  }
  function touches(e: KeyboardEvent) {
    if (e.key === "Escape" && !enCours) { e.preventDefault(); fermer(false); }
    if (e.key !== "Tab") return;
    const f = [...(boite.current?.querySelectorAll<HTMLElement>("button:not(:disabled), input:not(:disabled)") ?? [])];
    if (!f.length) { e.preventDefault(); return; }
    const premier = f[0], dernier = f[f.length - 1];
    if (e.shiftKey && document.activeElement === premier) { e.preventDefault(); dernier.focus(); }
    else if (!e.shiftKey && document.activeElement === dernier) { e.preventDefault(); premier.focus(); }
  }

  return (
    <motion.div className="modal-back" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.16 }}
      onMouseDown={(e) => { if (e.target === e.currentTarget && !enCours) fermer(false); }} onKeyDown={touches}>
      <motion.div ref={boite} className={`modal demande ${danger ? "danger" : ""}`} role="alertdialog" aria-modal="true" aria-labelledby={`${id}t`} aria-describedby={`${id}d`}
        initial={{ opacity: 0, y: 18, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 10, scale: 0.98 }} transition={{ duration: 0.2, ease: [0.2, 0.8, 0.2, 1] }}>
        <div className="demande-icone" aria-hidden="true">{danger ? <Trash2 size={22} /> : <HelpCircle size={22} />}</div>
        <h3 id={`${id}t`}>{d.titre}</h3>
        <div id={`${id}d`}>
          {d.cible && <p className="demande-cible" dir="auto">{d.cible}</p>}
          {d.detail && <div className="demande-detail">{d.detail}</div>}
        </div>
        {d.recopier && <label className="field">Pour confirmer, écrivez {d.recopier}<input className="input" value={mot} autoComplete="off" onChange={(e) => setMot(e.target.value)} disabled={enCours} /></label>}
        {erreur && <p className="callout bad" role="alert"><AlertTriangle size={17} /><span>{erreur}</span></p>}
        <div className="demande-actions">
          <button ref={annuler} type="button" className="btn" disabled={enCours} onClick={() => fermer(false)}>{d.annuler ?? "Annuler"}</button>
          <button type="button" className={`btn ${danger ? "danger plein" : "primary"}`} disabled={enCours || (!!d.recopier && mot.trim().toUpperCase() !== d.recopier)} onClick={() => void valider()}>
            {enCours ? <><span className="spinner" /> Un instant…</> : d.confirmer}</button>
        </div>
      </motion.div>
    </motion.div>
  );
}
