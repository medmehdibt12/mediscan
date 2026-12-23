import { ArrowRight, ExternalLink, Languages, Plus, Send, Trash2, Sparkles } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { bienvenue, couper, heureLocale, LANGUES, textes, type Langue } from "../lib/chatLangues";
import { useConfirmer } from "../lib/confirmer";
import { MediSense, type Pose } from "../components/MediSense";
import { calme } from "../lib/mouvement";
import { useToast } from "../lib/toast";
import type { ChatMessage, Conversation } from "../lib/types";

const LANGUE_CLE = "mediscan.langue";
function langueGardee(): Langue {
  try { const l = localStorage.getItem(LANGUE_CLE); return LANGUES.some((x) => x.v === l) ? (l as Langue) : "auto"; } catch { return "auto"; }
}

interface Source { label: string; n: number; titre: string; url?: string | null }
/** Sources regroupées par nom ; une page web citée reste un lien à part. */
function groupSources(src: ChatMessage["sources"]): Source[] {
  const m = new Map<string, Source>();
  for (const s of src) { const k = s.url ?? s.label; const e = m.get(k); if (e) e.n++; else m.set(k, { label: s.url ? `${s.label} : ${s.text}` : s.label, n: 1, titre: s.text, url: s.url }); }
  return [...m.values()];
}

const REFLEXION_MIN = 500;               // ms : la réponse locale est presque immédiate, on laisse voir que MediSense réfléchit
const attendre = (ms: number) => new Promise<void>((r) => window.setTimeout(r, ms));
const isUrgent = (m: ChatMessage) => m.role === "assistant" && (m.meta?.category === "urgence" || m.meta?.category === "detresse");

export default function Assistant() {
  const toast = useToast();
  const confirmer = useConfirmer();
  const { user } = useAuth();
  const [langue, setLangue] = useState<Langue>(langueGardee);
  const [convs, setConvs] = useState<Conversation[]>([]);
  const [cid, setCid] = useState<number | null>(null);
  const [msgs, setMsgs] = useState<ChatMessage[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [reaction, setReaction] = useState<Pose>("repos");          // expression juste après une réponse
  const end = useRef<HTMLDivElement>(null);
  const minuterie = useRef(0);
  useEffect(() => () => window.clearTimeout(minuterie.current), []);
  const pose: Pose = busy ? "reflexion" : reaction !== "repos" ? reaction : text ? "ecoute" : "repos";
  function reagir(p: Pose, ms: number) { window.clearTimeout(minuterie.current); setReaction(p); minuterie.current = window.setTimeout(() => setReaction("repos"), ms); }

  const loadList = useCallback(() => api.get<Conversation[]>("/chat/conversations").then(setConvs).catch(() => undefined), []);
  useEffect(() => { void loadList(); }, [loadList]);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [msgs, busy]);

  async function open(id: number) {
    setCid(id);
    try { setMsgs((await api.get<{ messages: ChatMessage[] }>(`/chat/conversations/${id}`)).messages); } catch (e) { toast(e instanceof Error ? e.message : "Erreur", "err"); }
  }
  function choisirLangue(l: Langue) { setLangue(l); try { localStorage.setItem(LANGUE_CLE, l); } catch { /* simple confort */ } }
  const remove = (c: Conversation) => void confirmer({
    titre: "Supprimer cette conversation ?", cible: c.title || "Conversation", detail: "Tous ses messages seront effacés. Vos médicaments et vos ordonnances ne changent pas.", confirmer: "Confirmer la suppression",
    action: async () => { await api.del(`/chat/conversations/${c.id}`); if (cid === c.id) { setCid(null); setMsgs([]); } void loadList(); }, succes: "Conversation supprimée.",
  });
  async function send(content: string) {
    const c = content.trim();
    if (!c || busy) return;
    setBusy(true); setText("");
    try {
      let id = cid;
      if (id === null) { id = (await api.post<Conversation>("/chat/conversations")).id; setCid(id); }
      setMsgs((m) => [...m, { id: -Date.now(), role: "user", content: c, sources: [], meta: {}, created_at: new Date().toISOString() }]);
      const [reply] = await Promise.all([api.post<ChatMessage>(`/chat/conversations/${id}/messages`, { content: c, heure_locale: heureLocale(), ...(langue === "auto" ? {} : { langue }) }), attendre(calme() ? 0 : REFLEXION_MIN)]);
      setMsgs((m) => [...m, reply]); void loadList();
      const aVerifier = isUrgent(reply) || reply.sources.some((s) => s.kind === "unverified");
      reagir(aVerifier ? "verifier" : "reponse", aVerifier ? 6000 : 3200);
    } catch (e) { toast(e instanceof Error ? e.message : "Message non envoyé.", "err"); setText(c); } finally { setBusy(false); }
  }
  const t = textes(langue);
  const derniers = msgs.length && msgs[msgs.length - 1].role === "assistant" ? msgs[msgs.length - 1].meta?.suggestions ?? [] : [];
  const prenom = (user?.full_name ?? "").split(" ")[0];
  const submit = (e: FormEvent) => { e.preventDefault(); void send(text); };

  return (
    <div>
      <div className="page-head chat-tete"><MediSense size={104} pose={pose} accueil />
        <div className="grow"><h2>MediSense</h2><p>Assistante IA de MediScan. Elle vous écoute, explique et vous oriente. Ce n’est pas un médecin : elle ne pose pas de diagnostic et ne prescrit rien.</p></div>
        <label className="chat-langue"><Languages size={16} aria-hidden="true" /><span className="sr-only">Langue de MediSense</span>
          <select className="input" value={langue} onChange={(e) => choisirLangue(e.target.value as Langue)}>{LANGUES.map((l) => <option key={l.v} value={l.v}>{l.l}</option>)}</select></label></div>
      <div className="chat">
        <aside className="glass convs">
          <button type="button" className="btn sm primary" onClick={() => { setCid(null); setMsgs([]); }}><Plus size={15} /> Nouvelle</button>
          {convs.map((c) => (
            <div key={c.id} className="row" style={{ gap: 0, flexWrap: "nowrap" }}>
              <button type="button" dir="auto" className={`grow ellipsis ${cid === c.id ? "on" : ""}`} onClick={() => void open(c.id)}>{c.title || "Conversation"}</button>
              <button type="button" aria-label={`Supprimer la conversation ${c.title || ""}`} className="btn sm ghost" onClick={() => remove(c)}><Trash2 size={13} /></button>
            </div>
          ))}
        </aside>
        <section className="glass conv">
          <div className="msgs" aria-live="polite">
            {msgs.length === 0 && <div className="msg assistant" dir="auto">{bienvenue(langue, prenom)}</div>}
            {msgs.map((m) => {
              const [corps, rappel] = couper(m.content, m.meta?.rappel);
              return (
                <div key={m.id} dir="auto" className={`msg ${m.role} ${isUrgent(m) ? "urgent" : ""}`} role={isUrgent(m) ? "alert" : undefined}>
                  {corps}
                  {(m.meta?.liens?.length ?? 0) > 0 && <div className="msg-liens">{m.meta.liens!.map((l) => <Link key={l.to} className="btn sm" to={l.to}>{l.label} <ArrowRight size={14} aria-hidden="true" /></Link>)}</div>}
                  {m.sources?.length > 0 && <div className="srcs">{groupSources(m.sources).map((x) => x.url
                    ? <a key={x.url} className="badge info" href={x.url} target="_blank" rel="noopener noreferrer">{x.label} <ExternalLink size={12} aria-hidden="true" /></a>
                    : <span key={x.label} className="badge info" title={x.titre}>{x.label}{x.n > 1 ? ` ×${x.n}` : ""}</span>)}</div>}
                  {m.meta?.reformule === true && <p className="msg-ia"><Sparkles size={13} aria-hidden="true" /> Phrase écrite par l’IA locale, comparée automatiquement aux sources. Elle peut se tromper.</p>}
                  {rappel && <p className="msg-rappel">{rappel}</p>}
                </div>
              );
            })}
            {busy && <div className="msg assistant typing" aria-label="MediSense écrit"><i /><i /><i /></div>}
            <div ref={end} />
          </div>
          {!busy && (msgs.length === 0 || derniers.length > 0) && <div className="sugg">{(msgs.length === 0 ? t.suggestions : derniers).map((s) => <button key={s} type="button" className="chip" dir="auto" onClick={() => void send(s)}>{s}</button>)}</div>}
          <form className="composer" onSubmit={submit}>
            <input className="input" dir="auto" value={text} maxLength={2000} placeholder={t.ecrire} onChange={(e) => setText(e.target.value)} aria-label="Votre message" />
            <button className="btn primary" type="submit" disabled={busy || !text.trim()} aria-label={t.envoyer}><Send size={17} /></button>
          </form>
        </section>
      </div>
    </div>
  );
}
