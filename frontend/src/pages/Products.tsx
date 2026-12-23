import { Check, Package, Pill, Plus, Search, Trash2 } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { api } from "../lib/api";
import { useConfirmer } from "../lib/confirmer";
import { useToast } from "../lib/toast";
import type { Medication, Product, Supplement } from "../lib/types";

interface Res { categories: Record<string, string>; products: Product[]; avertissement: string }
interface Found { available: boolean; results: Supplement[]; source: string; avis: string }

export default function Products() {
  const toast = useToast();
  const confirmer = useConfirmer();
  const [data, setData] = useState<Res | null>(null);
  const [taken, setTaken] = useState<Set<string>>(new Set());
  const [f, setF] = useState({ name: "", category: "complement_alimentaire", composition: "" });
  const [q, setQ] = useState("");
  const [found, setFound] = useState<Found | null>(null);
  const [busy, setBusy] = useState(false);
  const last = useRef(0);
  const oops = useCallback((x: unknown) => toast(x instanceof Error ? x.message : "Erreur", "err"), [toast]);
  const load = useCallback(() => {
    api.get<Res>("/products").then(setData).catch(oops);
    api.get<Medication[]>("/medications").then((l) => setTaken(new Set(l.filter((m) => m.active).map((m) => m.drug_name)))).catch(() => undefined);
  }, [oops]);
  useEffect(load, [load]);

  // recherche au fil de la frappe : seule la dernière réponse compte
  useEffect(() => {
    const id = ++last.current;
    if (q.trim().length < 3) { setFound(null); return; }
    const t = window.setTimeout(() => {
      api.get<Found>(`/products/complements?q=${encodeURIComponent(q.trim())}`).then((r) => { if (id === last.current) setFound(r); }).catch((x) => { if (id === last.current) oops(x); });
    }, 300);
    return () => window.clearTimeout(t);
  }, [q, oops]);

  const run = async (job: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    try { await job(); toast(ok, "ok"); load(); return true; } catch (x) { oops(x); return false; } finally { setBusy(false); }
  };
  const addOfficial = async (s: Supplement) => { if (await run(() => api.post("/products", { name: s.name.slice(0, 120), complement_ref: s.ref }), "Complément ajouté à vos produits.")) setQ(""); };
  async function add(e: FormEvent) {
    e.preventDefault();
    if (await run(() => api.post("/products", { name: f.name.trim(), category: f.category, composition: f.composition.trim() || null }), "Produit ajouté.")) setF({ ...f, name: "", composition: "" });
  }
  const del = (p: Product) => void confirmer({
    titre: "Supprimer ce produit ?", cible: p.name, detail: taken.has(p.name) ? "Il reste dans « Mes médicaments » : supprimez-le aussi là-bas si vous ne le prenez plus." : "Vous pourrez l’ajouter de nouveau plus tard.",
    confirmer: "Confirmer la suppression", action: async () => { await api.del(`/products/${p.id}`); load(); }, succes: "Produit supprimé.",
  });

  return (
    <div>
      <div className="page-head"><h2>Mes produits</h2><p>Vos compléments alimentaires et les produits absents de la base. Touchez « Je le prends » pour que MediScan les compare à vos médicaments.</p></div>

      <section className="glass card">
        <label className="field" style={{ margin: 0 }}>Chercher un complément alimentaire
          <input className="input" type="search" value={q} maxLength={80} onChange={(e) => setQ(e.target.value)} placeholder="Nom ou marque écrits sur la boîte" /></label>
        {found && !found.available && <p className="small muted" style={{ marginTop: ".8rem" }}>La liste officielle n’est pas encore installée sur ce serveur. Vous pouvez ajouter votre produit à la main ci-dessous.</p>}
        {found?.available && found.results.length === 0 && <p className="small muted" style={{ marginTop: ".8rem" }}>Aucun complément trouvé. La liste est française : un produit vendu en Tunisie peut ne pas y être. Ajoutez-le à la main ci-dessous.</p>}
        {found?.results.map((s) => (
          <div key={s.ref} className="row spread" style={{ alignItems: "flex-start", flexWrap: "nowrap", padding: ".8rem 0", borderBottom: "1px solid var(--border)" }}>
            <div style={{ minWidth: 0 }}>
              <strong>{s.name}</strong>{s.brand && <span className="muted small"> · {s.brand}</span>}
              <div className="small muted">{s.actives === null ? "Composition illisible dans la liste officielle." : s.actives.length ? `${s.actives.slice(0, 6).join(", ")}${s.actives.length > 6 ? `… (${s.actives.length} ingrédients actifs)` : ""}` : "Aucun ingrédient actif déclaré."}</div>
              {s.followed.length > 0 && <div className="small">Contrôlé avec vos médicaments : <strong>{s.followed.join(", ")}</strong></div>}
            </div>
            <button type="button" className="btn sm" disabled={busy} aria-label={`Ajouter ${s.name}`} onClick={() => void addOfficial(s)}><Plus size={14} /> Ajouter</button>
          </div>
        ))}
        {found && found.results.length > 0 && <p className="small faint" style={{ marginTop: ".8rem" }}>Source : {found.source}. {found.avis}</p>}
      </section>

      <details className="glass card" style={{ marginTop: "1rem" }} open={found !== null && found.results.length === 0}>
        <summary style={{ cursor: "pointer" }}><Search size={15} aria-hidden="true" /> Je ne trouve pas mon produit : l’ajouter à la main</summary>
        <form onSubmit={add} style={{ marginTop: "1rem" }}>
          <div className="grid2">
            <label className="field">Nom du produit<input className="input" required minLength={2} maxLength={120} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="ex. Lactibiane Référence" /></label>
            <label className="field">Catégorie<select className="input" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>{Object.entries(data?.categories ?? { complement_alimentaire: "Complément alimentaire" }).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
          </div>
          <label className="field">Composition (facultatif, telle qu’écrite sur la boîte, séparée par des virgules)<input className="input" maxLength={255} value={f.composition} onChange={(e) => setF({ ...f, composition: e.target.value })} placeholder="ex. fer, vitamine C" /></label>
          <button className="btn primary" type="submit" disabled={busy}><Plus size={16} /> Ajouter</button>
        </form>
      </details>

      {data && data.products.length === 0 && <div className="glass card empty" style={{ marginTop: "1rem" }}><Package size={34} /><p>Aucun produit personnel.</p></div>}
      {data?.products.map((p) => (
        <div key={p.id} className="glass med" style={{ marginTop: ".8rem" }}>
          <div style={{ minWidth: 0 }}><div className="row"><strong>{p.name}</strong><span className={`badge ${p.officiel ? "info" : "user"}`}>{p.officiel ? "Composition officielle" : "Non vérifié"}</span><span className="badge none">{p.category_label}</span></div>{p.composition && <div className="small muted">{p.composition}</div>}</div>
          <div className="row">
            {taken.has(p.name) ? <span className="badge ok"><Check size={13} /> Dans mes traitements</span>
              : <button className="btn sm" type="button" disabled={busy} onClick={() => void run(() => api.post(`/products/${p.id}/prendre`, {}), "Ajouté à vos traitements : regardez vos alertes.")}><Pill size={15} /> Je le prends</button>}
            <button className="btn sm danger" type="button" aria-label={`Supprimer ${p.name}`} disabled={busy} onClick={() => del(p)}><Trash2 size={15} /></button>
          </div>
        </div>
      ))}
      {data && data.products.length > 0 && <p className="small faint" style={{ marginTop: "1rem" }}>MediScan contrôle seulement le millepertuis, le potassium, le fer, le calcium, le zinc et la vitamine A des compléments. Pour le reste, montrez la boîte à un pharmacien.</p>}
    </div>
  );
}
