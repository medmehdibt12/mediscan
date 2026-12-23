import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, ArrowRight, Camera, Check, FileText, History, RotateCw, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Attente } from "../components/Attente";
import { ConseilsPhoto } from "../components/ConseilsPhoto";
import { Dropzone, useWindowDrop } from "../components/Dropzone";
import { FieldCell } from "../components/FieldCell";
import { NameField, type Patch } from "../components/NameField";
import { api } from "../lib/api";
import { fileSize } from "../lib/format";
import { compressImage } from "../lib/compress";
import { handoff, checkFile } from "../lib/handoff";
import { blockers, canConfirm, effectiveName, FIELD_KEYS, summarize } from "../lib/scanValidation";
import { useConfirmer } from "../lib/confirmer";
import { photoDeLApplication } from "../lib/mobile";
import { useToast } from "../lib/toast";
import type { Scan, ScanItem } from "../lib/types";

type Phase = "idle" | "analyzing" | "review" | "confirming" | "done";
interface Confirmed { medications: { id: number; drug_name: string; verifie: boolean }[] }

const STEPS = ["Déposer", "Analyser", "Vérifier", "Confirmer"];
const stepIndex: Record<Phase, number> = { idle: 0, analyzing: 1, review: 2, confirming: 3, done: 3 };

/** Lignes lues sur l’ordonnance mais rattachées à aucun médicament : elles ne doivent pas disparaître en silence. */
function unreadLines(scan: Scan | null): string[] {
  const q = scan?.quality;
  if (!Array.isArray(q)) return [];
  return q.flatMap((page) => {
    const l = (page as { lignes_non_utilisees?: { text?: string }[] } | null)?.lignes_non_utilisees;
    return Array.isArray(l) ? l.map((x) => x.text ?? "").filter(Boolean) : [];
  });
}

/** Photo prise de travers ou à l'envers : on dit qu'elle a été remise droite, sinon l'aperçu et la lecture semblent ne pas correspondre. */
function pageTournee(scan: Scan | null): boolean {
  return Array.isArray(scan?.quality) && scan.quality.some((p) => ((p as { document?: { rotation?: number } } | null)?.document?.rotation ?? 0) !== 0);
}

export default function Scanner() {
  const toast = useToast();
  const confirmer = useConfirmer();
  const [params, setParams] = useSearchParams();
  const [phase, setPhase] = useState<Phase>("idle");
  const [scan, setScan] = useState<Scan | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Confirmed | null>(null);
  const [error, setError] = useState("");
  const urlRef = useRef<string | null>(null);

  const setItems = (fn: (it: ScanItem[]) => ScanItem[]) => setScan((s) => (s ? { ...s, items: fn(s.items) } : s));

  const start = useCallback(async (original: File) => {
    const f = await compressImage(original);
    const err = checkFile(f);
    if (err) { toast(err, "err"); return; }
    if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    urlRef.current = f.type.startsWith("image/") ? URL.createObjectURL(f) : null;
    setParams({}, { replace: true });
    setFile(f); setPreview(urlRef.current); setError(""); setScan(null); setResult(null); setPhase("analyzing");
    try {
      const s = await api.upload<Scan>("/scans", f);
      setScan(s); setPhase("review");
      if (!s.items.length) toast("Aucun médicament n’a pu être lu. Essayez une photo plus nette, bien cadrée.", "info");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Analyse impossible."); setPhase("idle");
    }
  }, [toast, setParams]);

  useEffect(() => { const f = handoff.take(); if (f) void start(f); }, [start]);
  // application Android : photo prise pendant que le téléphone avait fermé MediScan
  const photoRendue = params.get("photo") === "1";
  useEffect(() => {
    if (!photoRendue) return;
    setParams({}, { replace: true });
    void photoDeLApplication().then((f) => { if (f) void start(f); else setError("La photo n’a pas pu être récupérée. Reprenez-la."); });
  }, [photoRendue, setParams, start]);
  useEffect(() => () => { if (urlRef.current) URL.revokeObjectURL(urlRef.current); }, []);
  const over = useWindowDrop((f) => { if (phase === "idle") void start(f); else toast("Terminez ou annulez l’analyse en cours avant d’en déposer une autre.", "info"); }, phase !== "analyzing");

  async function apply(item: ScanItem, p: Patch): Promise<boolean> {
    if (!scan) return false;
    setBusy(true);
    try {
      const updated = await api.patch<ScanItem>(`/scans/${scan.id}/items/${item.id}`, p);
      setItems((l) => l.map((x) => (x.id === updated.id ? updated : x)));
      return true;
    } catch (e) { toast(e instanceof Error ? e.message : "Correction impossible.", "err"); return false; } finally { setBusy(false); }
  }

  async function confirm() {
    if (!scan) return;
    const ids = scan.items.filter(canConfirm).map((i) => i.id);
    if (!ids.length) return;
    setPhase("confirming"); setBusy(true);
    try {
      setResult(await api.post<Confirmed>(`/scans/${scan.id}/confirm`, { item_ids: ids }));
      setPhase("done");
    } catch (e) { toast(e instanceof Error ? e.message : "Confirmation impossible.", "err"); setPhase("review"); } finally { setBusy(false); }
  }

  // reprise d'une ordonnance en attente (notification, lien) : /app/scanner?scan=12
  const demande = Number(params.get("scan")) || null;
  useEffect(() => {
    if (!demande) return;
    let vivant = true;
    setError("");
    api.get<Scan>(`/scans/${demande}`).then((s) => {
      if (!vivant) return;
      if (s.status !== "needs_review") { toast("Cette ordonnance a déjà été traitée.", "info"); setParams({}, { replace: true }); return; }
      if (urlRef.current) { URL.revokeObjectURL(urlRef.current); urlRef.current = null; }
      setFile(null); setPreview(null); setResult(null); setScan(s); setPhase("review");
    }).catch(() => { if (vivant) { setError("Cette ordonnance n’existe plus. Vous pouvez en scanner une nouvelle."); setParams({}, { replace: true }); } });
    return () => { vivant = false; };
  }, [demande, setParams, toast]);

  async function supprimer() {
    if (!scan) return;
    const noms = scan.items.map((i) => effectiveName(i)).filter(Boolean).slice(0, 4).join(", ");
    await confirmer({
      titre: "Supprimer cette lecture ?", cible: noms || "Ordonnance sans médicament reconnu", detail: "Les médicaments que vous avez déjà confirmés restent dans votre liste.",
      confirmer: "Confirmer la suppression", action: async () => { await api.del(`/scans/${scan.id}`); reset(); }, succes: "Lecture supprimée.",
    });
  }

  const reprise = phase === "review" && !file;
  const reset = () => { setParams({}, { replace: true }); setScan(null); setFile(null); setPreview(null); setResult(null); setPhase("idle"); };
  const plusTard = () => { reset(); toast("Vous retrouverez cette ordonnance dans « Mes ordonnances ».", "info"); };
  const sum = scan ? summarize(scan.items) : null;

  return (
    <div>
      <div className="page-head"><h2>Scanner une ordonnance</h2><p>Déposez une photo ou un PDF. Vous relisez, vous corrigez, vous confirmez : aucun médicament n’entre dans votre liste sans votre accord.</p></div>
      <div className="stepper" aria-label="Étapes">
        {STEPS.map((s, i) => <span key={s} className={`s ${i === stepIndex[phase] ? "on" : i < stepIndex[phase] || phase === "done" ? "done" : ""}`}>{i < stepIndex[phase] || phase === "done" ? <Check size={14} /> : <span>{i + 1}</span>}<span>{s}</span></span>)}
      </div>

      {over && <div className="drop-veil"><div>Relâchez pour analyser l’ordonnance</div></div>}

      {phase === "idle" && (
        <>
          {error && <div className="callout bad" role="alert" style={{ marginBottom: "1rem" }}><AlertTriangle size={18} /><div className="grow"><strong>La lecture n’a pas abouti.</strong><div className="small">{error}</div></div>{file && <button className="btn sm" type="button" onClick={() => void start(file)}>Réessayer</button>}</div>}
          <Dropzone onFile={(f) => void start(f)} onError={(m) => toast(m, "err")} />
          <div className="row" style={{ marginTop: "1rem" }}>
            <button className="btn" type="button" onClick={() => document.getElementById("camera-input")?.click()}><Camera size={17} /> Prendre une photo</button>
            <Link className="btn ghost" to="/app/ordonnances"><History size={17} /> Consulter mes anciennes ordonnances</Link>
          </div>
          <ConseilsPhoto />
        </>
      )}

      {phase === "analyzing" && (
        <div className="glass analyzing" aria-live="polite">
          <div className="scanbox">{preview ? <img src={preview} alt="Ordonnance en cours d’analyse" /> : <FileText size={60} style={{ margin: "4rem auto", color: "#64748b" }} />}<i /></div>
          <Attente />
          {file && <p className="faint small">{file.name} · {fileSize(file.size)}</p>}
        </div>
      )}

      {(phase === "review" || phase === "confirming") && scan && (
        <div className="review">
          <div>
            {scan.items.length === 0 && (
              <div className="glass card empty"><AlertTriangle size={34} /><p><strong>Nous n’avons pas trouvé de médicament sur cette image.</strong></p><p className="small">La photo est peut-être floue, trop sombre ou coupée. Reprenez-la en suivant les conseils, ou ajoutez vos médicaments avec l’aide de votre pharmacien.</p><button className="btn primary" type="button" onClick={reset}>Réessayer avec une autre photo</button></div>
            )}
            {scan.items.length > 0 && <h3 className="titre-lus">Médicaments détectés</h3>}
            {pageTournee(scan) && <div className="callout" style={{ marginBottom: "1rem" }}><RotateCw size={18} /><span>Votre photo n’était pas dans le bon sens : nous l’avons remise droite avant de la lire.</span></div>}
            {unreadLines(scan).length > 0 && (
              <div className="glass card" role="alert" style={{ marginBottom: "1rem" }}>
                <p><AlertTriangle size={16} /> <strong>{unreadLines(scan).length} ligne{unreadLines(scan).length > 1 ? "s" : ""} de l’ordonnance n’{unreadLines(scan).length > 1 ? "ont" : "a"} pas pu être rattachée{unreadLines(scan).length > 1 ? "s" : ""} à un médicament.</strong> Vérifiez l’ordonnance : un médicament a peut-être été manqué.</p>
                <ul className="small muted">{unreadLines(scan).map((t, i) => <li key={i}>« {t} »</li>)}</ul>
              </div>
            )}
            <AnimatePresence initial={false}>
              {scan.items.filter((it) => it.status !== "confirmed").map((it, idx) => {
                const bl = blockers(it); const rej = it.status === "rejected";
                return (
                  <motion.div key={it.id} layout initial={{ opacity: 0, y: 18 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: idx * 0.05 }} className={`glass item ${rej ? "rejected" : bl.length ? "blocked" : "ready"}`}>
                    <div className="item-head">
                      <span className="badge info">Ligne {idx + 1}</span>
                      {rej ? <span className="badge none">Écarté</span> : bl.length === 0 ? <span className="badge ok"><Check size={12} /> Prêt à confirmer</span> : <span className="badge warn">{bl.join(" · ")}</span>}
                      <span className="grow" />
                      {!rej && <button type="button" className="btn sm ghost danger" disabled={busy} onClick={() => void apply(it, { reject: true })} title="Écarter cette ligne"><Trash2 size={14} /> Écarter</button>}
                    </div>
                    {it.nom_lu && <div className="raw" title="Texte lu sur l’ordonnance">« {it.nom_lu} »</div>}
                    {!rej && (
                      <div className="fields">
                        <NameField item={it} apply={(p) => apply(it, p)} busy={busy} />
                        {FIELD_KEYS.map((k) => <FieldCell key={k} item={it} field={k} apply={(p) => apply(it, p)} busy={busy} />)}
                      </div>
                    )}
                  </motion.div>
                );
              })}
            </AnimatePresence>
            {sum && scan.items.length > 0 && (
              <div className="glass sumbar" role="region" aria-label="Récapitulatif">
                <div className="grow"><strong>{sum.ready}</strong> prêt{sum.ready > 1 ? "s" : ""} sur <strong>{sum.total}</strong>{sum.blocked > 0 && <span className="muted small"> · {sum.blocked} à valider avant confirmation</span>}</div>
                <button className="btn danger" type="button" onClick={() => void supprimer()}><Trash2 size={16} /> Supprimer</button>
                <button className="btn" type="button" onClick={plusTard}><X size={16} /> Plus tard</button>
                <button className="btn primary" type="button" disabled={sum.ready === 0 || busy} onClick={() => void confirm()}>
                  {phase === "confirming" ? <span className="spinner" /> : <Check size={17} />} Confirmer {sum.ready > 0 ? `(${sum.ready})` : ""}
                </button>
              </div>
            )}
                      </div>
          <aside className="glass preview">{preview ? <img src={preview} alt="Ordonnance déposée" /> : <div className="empty"><FileText size={36} />{reprise ? "Prenez votre feuille : la photo n’est jamais enregistrée." : "PDF"}</div>}{!reprise && <p className="small muted" style={{ margin: ".6rem .3rem 0" }}>L’image reste sur votre appareil : elle n’est pas enregistrée par le serveur.</p>}</aside>
        </div>
      )}

      {phase === "done" && result && (
        <div className="glass card done-art">
          <div className="tick"><Check size={44} strokeWidth={3} /></div>
          <h2>{result.medications.length} médicament{result.medications.length > 1 ? "s" : ""} ajouté{result.medications.length > 1 ? "s" : ""}</h2>
          <div className="reads" style={{ justifyContent: "center", margin: ".8rem 0" }}>
            {result.medications.map((m) => <span key={m.id} className={`badge ${m.verifie ? "ok" : "user"}`}>{m.drug_name}{!m.verifie && " · non vérifié"}</span>)}
          </div>
          {result.medications.some((m) => !m.verifie) && <p className="small muted">Les produits non vérifiés ne sont pas contrôlés pour les interactions : parlez-en à votre pharmacien.</p>}
          <div className="row" style={{ justifyContent: "center", marginTop: "1rem" }}>
            <Link className="btn primary" to="/app/planning">Voir le planning <ArrowRight size={16} /></Link>
            <Link className="btn" to="/app/alertes">Voir les alertes</Link>
            <button className="btn ghost" type="button" onClick={reset}>Scanner une autre ordonnance</button>
          </div>
        </div>
      )}
    </div>
  );
}
