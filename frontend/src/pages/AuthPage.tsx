import { AnimatePresence, motion } from "framer-motion";
import { Eye, EyeOff } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Marque } from "../components/Art";
import { Lamp, type Humeur } from "../components/Lamp";
import { useAuth } from "../lib/auth";
import { calme as reducedMotion } from "../lib/mouvement";

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
const GRAND_ECRAN = "(min-width: 1000px)";
const MOTS: Record<Humeur, string> = { calme: "", content: "Ravie de vous voir !", regarde: "Je regarde avec vous.", cache: "Je ferme les yeux pendant que vous écrivez.", erreur: "Vérifions cela ensemble." };

/** Vrai sur un écran assez large pour la lampe sur pied ; suit le redimensionnement. */
function useGrandEcran() {
  const [v, setV] = useState(() => window.matchMedia?.(GRAND_ECRAN).matches ?? false);
  useEffect(() => { const q = window.matchMedia?.(GRAND_ECRAN); if (!q) return; const f = () => setV(q.matches); q.addEventListener("change", f); return () => q.removeEventListener("change", f); }, []);
  return v;
}

/**
 * Page de connexion / inscription. La lampe s'allume seule après une seconde (personne ne reste devant un écran sombre), puis réagit à la
 * saisie ; la cordelette l'éteint ou la rallume. Suspendue pour la connexion, sur pied pour l'inscription sur grand écran.
 */
export function AuthPage({ mode }: { mode: "login" | "register" }) {
  const { login, register } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  const from = typeof (loc.state as { from?: string } | null)?.from === "string" && (loc.state as { from: string }).from.startsWith("/app") ? (loc.state as { from: string }).from : "/app";

  const reg = mode === "register";
  const [on, setOn] = useState(reducedMotion);            // sans animation : le formulaire est directement visible
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [terms, setTerms] = useState(false);
  const [show, setShow] = useState(false);
  const [touched, setTouched] = useState<Record<string, boolean>>({});
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [shake, setShake] = useState(0);
  const [champ, setChamp] = useState<"" | "email" | "password">("");
  const [passager, setPassager] = useState<Humeur | null>(null);       // réaction brève : accueil ou erreur
  const first = useRef<HTMLInputElement>(null);
  const touche = useRef(false);                                        // l'utilisateur a déjà manipulé la lampe
  const pied = useGrandEcran() && reg;
  const humeur: Humeur = passager ?? (champ === "email" ? "regarde" : champ === "password" ? "cache" : "calme");

  useEffect(() => { if (on) return; const t = window.setTimeout(() => { if (!touche.current) { setOn(true); setPassager("content"); } }, 1100); return () => window.clearTimeout(t); }, [on]);
  useEffect(() => { if (!passager) return; const t = window.setTimeout(() => setPassager(null), passager === "erreur" ? 2600 : 1400); return () => window.clearTimeout(t); }, [passager, shake]);
  function basculer() { touche.current = true; setChamp(""); setPassager(on ? null : "content"); setOn(!on); }
  function refuser() { setPassager("erreur"); setShake((n) => n + 1); }

  // si l'utilisateur a allumé la lampe lui-même, le focus passe au premier champ (sinon le clavier d'un téléphone s'ouvrirait tout seul)
  useEffect(() => { if (!on || !touche.current) return; const t = window.setTimeout(() => first.current?.focus({ preventScroll: true }), reducedMotion() ? 0 : 650); return () => window.clearTimeout(t); }, [on]);
  useEffect(() => { setErr(""); setTouched({}); }, [mode]);

  const problems = {
    email: !email ? "Saisissez votre adresse e-mail." : !EMAIL.test(email.trim()) ? "Cette adresse e-mail n'a pas un format valide." : "",
    password: !password ? "Saisissez votre mot de passe." : reg && password.length < 8 ? `8 caractères minimum (${password.length}/8).` : "",
    terms: reg && !terms ? "Cette case est nécessaire pour créer un compte." : "",
  };
  const show_ = (k: keyof typeof problems) => (touched[k] ? problems[k] : "");

  function go(target: "login" | "register") {
    nav(target === "login" ? "/connexion" : "/inscription", { replace: true, state: loc.state });
  }

  async function submit(e: FormEvent) {
    e.preventDefault(); setErr("");
    setTouched({ email: true, password: true, terms: true });
    if (problems.email || problems.password || problems.terms) { refuser(); return; }
    setBusy(true);
    try {
      if (reg) await register(email.trim(), password, name.trim(), terms); else await login(email.trim(), password);
      nav(from, { replace: true });
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Erreur inattendue");
      refuser();
    } finally { setBusy(false); }
  }

  return (
    <div className={`auth-scene ${on ? "lit" : ""} ${pied ? "pied" : ""}`}>
      <Link to="/" className="brand auth-marque"><Marque size={36} surSombre /></Link>
      <Link to="/" className="auth-back small">Retour à l’accueil</Link>

      <div className="lamp-stage"><Lamp on={on} onToggle={basculer} humeur={humeur} forme={pied ? "pied" : "suspendue"} progression={email.length / 26} /></div>

      <div className="auth-slot">
        <AnimatePresence initial={false} mode="wait">
          {!on ? (
            <motion.p key="hint" className="lamp-hint" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0, transition: { duration: 0.1 } }}>
              Tirez la cordelette ou touchez la lampe pour {reg ? "créer votre compte" : "vous connecter"}.
            </motion.p>
          ) : (
            <motion.form key="form" className="auth-card" onSubmit={submit} noValidate
              initial={{ opacity: 0, y: -14, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1, transition: { delay: reducedMotion() ? 0 : 0.35, duration: 0.35, ease: "easeOut" } }}
              exit={{ opacity: 0, y: -10, scale: 0.98, transition: { duration: 0.18 } }}>
              <motion.div key={shake} animate={shake ? { x: [0, -7, 7, -5, 5, 0] } : undefined} transition={{ duration: 0.4 }}>
                <div className="seg" role="tablist" aria-label="Connexion ou inscription">
                  <button type="button" role="tab" aria-selected={!reg} className={!reg ? "on" : ""} onClick={() => go("login")}>Connexion</button>
                  <button type="button" role="tab" aria-selected={reg} className={reg ? "on" : ""} onClick={() => go("register")}>Inscription</button>
                </div>

                <h2>{reg ? "Créer votre compte" : "Bon retour"}</h2>
                <p className="muted small auth-mot">{MOTS[humeur] || (reg ? "Vos données de santé restent les vôtres." : "Connectez-vous pour retrouver vos médicaments.")}</p>

                {reg && <label className="field">Prénom ou nom (facultatif)<input className="input" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" maxLength={80} /></label>}
                <label className="field">Adresse e-mail
                  <input ref={first} className={`input ${show_("email") ? "bad" : ""}`} type="email" inputMode="email" value={email} onChange={(e) => setEmail(e.target.value)} onFocus={() => setChamp("email")} onBlur={() => { setChamp(""); setTouched((t) => ({ ...t, email: !!email })); }}
                    autoComplete="email" aria-invalid={!!show_("email")} aria-describedby="e-email" />
                  <span id="e-email" className="field-err" role={show_("email") ? "alert" : undefined}>{show_("email")}</span>
                </label>
                <label className="field">Mot de passe{reg && " (8 caractères minimum)"}
                  <span className="pw">
                    <input className={`input ${show_("password") ? "bad" : ""}`} type={show ? "text" : "password"} value={password} onChange={(e) => setPassword(e.target.value)} onFocus={() => setChamp("password")} onBlur={() => { setChamp(""); setTouched((t) => ({ ...t, password: !!password })); }}
                      autoComplete={reg ? "new-password" : "current-password"} aria-invalid={!!show_("password")} aria-describedby="e-pw" />
                    <button type="button" className="pw-eye" onClick={() => setShow((s) => !s)} aria-label={show ? "Masquer le mot de passe" : "Afficher le mot de passe"}>{show ? <EyeOff size={18} /> : <Eye size={18} />}</button>
                  </span>
                  <span id="e-pw" className="field-err" role={show_("password") ? "alert" : undefined}>{show_("password")}</span>
                </label>
                {reg && (
                  <div>
                    <label className="checkline"><input type="checkbox" checked={terms} onChange={(e) => { setTerms(e.target.checked); setTouched((t) => ({ ...t, terms: true })); }} />
                      <span>Je comprends que MediScan est une aide à la décision qui ne remplace pas un professionnel de santé, et j’accepte le traitement de mes données de santé pour le fonctionnement du service.</span></label>
                    <span className="field-err" role={show_("terms") ? "alert" : undefined}>{show_("terms")}</span>
                  </div>
                )}
                {err && <p className="err-text" role="alert">{err}</p>}
                <button className="btn primary lg" style={{ width: "100%" }} disabled={busy}>{busy ? <><span className="spinner on-accent" /> {reg ? "Création…" : "Connexion…"}</> : reg ? "Créer mon compte" : "Se connecter"}</button>
              </motion.div>
            </motion.form>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}
