import { Package, Plus, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api } from "../lib/api";
import { useToast } from "../lib/toast";
import type { Product } from "../lib/types";

interface Res { categories: Record<string, string>; products: Product[]; avertissement: string }

export default function Products() {
  const toast = useToast();
  const [data, setData] = useState<Res | null>(null);
  const [f, setF] = useState({ name: "", category: "complement_alimentaire", composition: "" });
  const load = useCallback(() => { api.get<Res>("/products").then(setData).catch((e) => toast(e.message, "err")); }, [toast]);
  useEffect(load, [load]);

  async function add(e: FormEvent) {
    e.preventDefault();
    try { await api.post("/products", { name: f.name.trim(), category: f.category, composition: f.composition.trim() || null }); setF({ ...f, name: "", composition: "" }); toast("Produit ajouté.", "ok"); load(); }
    catch (x) { toast(x instanceof Error ? x.message : "Erreur", "err"); }
  }
  async function del(p: Product) {
    if (!window.confirm(`Supprimer « ${p.name} » de vos produits ?`)) return;
    try { await api.del(`/products/${p.id}`); load(); } catch (x) { toast(x instanceof Error ? x.message : "Erreur", "err"); }
  }

  return (
    <div>
      <div className="page-head"><h2>Mes produits</h2><p>Compléments alimentaires, parapharmacie ou médicaments absents de la base. Ils restent chez vous, ne sont jamais présentés comme vérifiés, et leurs interactions ne sont pas contrôlées.</p></div>
      <form className="glass card" onSubmit={add}>
        <div className="grid2">
          <label className="field">Nom du produit<input className="input" required minLength={2} maxLength={120} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="ex. Lactibiane Référence" /></label>
          <label className="field">Catégorie<select className="input" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>{Object.entries(data?.categories ?? { complement_alimentaire: "Complément alimentaire" }).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        </div>
        <label className="field">Composition (facultatif, telle qu’écrite sur la boîte)<input className="input" maxLength={255} value={f.composition} onChange={(e) => setF({ ...f, composition: e.target.value })} /></label>
        <button className="btn primary" type="submit"><Plus size={16} /> Ajouter</button>
      </form>
      {data && data.products.length === 0 && <div className="glass card empty"><Package size={34} /><p>Aucun produit personnel.</p></div>}
      {data?.products.map((p) => (
        <div key={p.id} className="glass med" style={{ marginTop: ".8rem" }}>
          <div><div className="row"><strong>{p.name}</strong><span className="badge user">Non vérifié</span><span className="badge none">{p.category_label}</span></div>{p.composition && <div className="small muted">{p.composition}</div>}</div>
          <button className="btn sm danger" type="button" aria-label={`Supprimer ${p.name}`} onClick={() => void del(p)}><Trash2 size={15} /></button>
        </div>
      ))}
      {data && <p className="small faint" style={{ marginTop: "1rem" }}>{data.avertissement}</p>}
    </div>
  );
}
