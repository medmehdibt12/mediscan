import { Plus, Send, Sparkles, Trash2 } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { api } from "../lib/api";
import { MediSense, type Pose } from "../components/MediSense";
import { calme } from "../lib/mouvement";
import { useToast } from "../lib/toast";
import type { ChatMessage, Conversation } from "../lib/types";

const SUGGESTIONS = ["Quelles interactions entre mes médicaments ?", "À quelle heure prendre mes médicaments ?", "Y a-t-il des doublons dans mon traitement ?", "Quelle est la dose maximale de paracétamol ?"];

function groupSources(src: ChatMessage["sources"]): [string, number, string][] {
  const m = new Map<string, [number, string]>();
  for (const s of src) { const e = m.get(s.label); if (e) e[0]++; else m.set(s.label, [1, s.text]); }
  return [...m].map(([l, [n, t]]) => [l, n, t]);
}

const REFLEXION_MIN = 500;               // ms : la réponse locale est presque immédiate, on laisse voir que MediSense réfléchit
const attendre = (ms: number) => new Promise<void>((r) => window.setTimeout(r, ms));
const isUrgent = (m: ChatMessage) => m.role === "assistant" && (m.meta?.category === "urgence" || m.meta?.category === "detresse");

export default function Assistant() {
  const toast = useToast();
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
  async function remove(id: number) {
    if (!window.confirm("Supprimer cette conversation ?")) return;
    await api.del(`/chat/conversations/${id}`).catch(() => undefined);
    if (cid === id) { setCid(null); setMsgs([]); }
    void loadList();
  }
  async function send(content: string) {
    const c = content.trim();
    if (!c || busy) return;
    setBusy(true); setText("");
    try {
      let id = cid;
      if (id === null) { id = (await api.post<Conversation>("/chat/conversations")).id; setCid(id); }
      setMsgs((m) => [...m, { id: -Date.now(), role: "user", content: c, sources: [], meta: {}, created_at: new Date().toISOString() }]);
      const [reply] = await Promise.all([api.post<ChatMessage>(`/chat/conversations/${id}/messages`, { content: c }), attendre(calme() ? 0 : REFLEXION_MIN)]);
      setMsgs((m) => [...m, reply]); void loadList();
      const aVerifier = isUrgent(reply) || reply.sources.some((s) => s.kind === "unverified");
      reagir(aVerifier ? "verifier" : "reponse", aVerifier ? 6000 : 3200);
    } catch (e) { toast(e instanceof Error ? e.message : "Message non envoyé.", "err"); setText(c); } finally { setBusy(false); }
  }
  const submit = (e: FormEvent) => { e.preventDefault(); void send(text); };

  return (
    <div>
      <div className="page-head chat-tete"><MediSense size={104} pose={pose} accueil />
        <div><h2>MediSense</h2><p>Assistante IA de MediScan. Elle répond à partir de votre dossier et de sources documentées. Ce n’est pas un médecin : elle ne pose pas de diagnostic et ne prescrit rien.</p></div></div>
      <div className="chat">
        <aside className="glass convs">
          <button type="button" className="btn sm primary" onClick={() => { setCid(null); setMsgs([]); }}><Plus size={15} /> Nouvelle</button>
          {convs.map((c) => (
            <div key={c.id} className="row" style={{ gap: 0, flexWrap: "nowrap" }}>
              <button type="button" dir="auto" className={`grow ellipsis ${cid === c.id ? "on" : ""}`} onClick={() => void open(c.id)}>{c.title || "Conversation"}</button>
              <button type="button" aria-label="Supprimer la conversation" className="btn sm ghost" onClick={() => void remove(c.id)}><Trash2 size={13} /></button>
            </div>
          ))}
        </aside>
        <section className="glass conv">
          <div className="msgs" aria-live="polite">
            {msgs.length === 0 && (
              <div className="empty"><Sparkles size={34} /><p>Posez une question sur vos médicaments.</p></div>
            )}
            {msgs.map((m) => (
              <div key={m.id} dir="auto" className={`msg ${m.role} ${isUrgent(m) ? "urgent" : ""}`} role={isUrgent(m) ? "alert" : undefined}>
                {m.content}
                {m.sources?.length > 0 && <div className="srcs">{groupSources(m.sources).map(([label, n, title]) => <span key={label} className="badge info" title={title}>{label}{n > 1 ? ` ×${n}` : ""}</span>)}</div>}
              </div>
            ))}
            {busy && <div className="msg assistant typing" aria-label="MediSense écrit"><i /><i /><i /></div>}
            <div ref={end} />
          </div>
          {msgs.length === 0 && <div className="sugg">{SUGGESTIONS.map((s) => <button key={s} type="button" className="chip" onClick={() => void send(s)}>{s}</button>)}</div>}
          <form className="composer" onSubmit={submit}>
            <input className="input" dir="auto" value={text} maxLength={2000} placeholder="Votre question…" onChange={(e) => setText(e.target.value)} aria-label="Votre question" />
            <button className="btn primary" type="submit" disabled={busy || !text.trim()} aria-label="Envoyer"><Send size={17} /></button>
          </form>
        </section>
      </div>
    </div>
  );
}
