import { AnimatePresence, motion } from "framer-motion";
import { Eye, EyeOff, Lightbulb } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Lamp } from "../components/Lamp";
import { Benzene, Hygieia, Molecule } from "../components/Medical";
import { useAuth } from "../lib/auth";

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
const reducedMotion = () => typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

/** Page de connexion / inscription : une lampe à allumer fait apparaître le formulaire. Les deux formulaires appellent le vrai backend. */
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
  const first = useRef<HTMLInputElement>(null);

  // le focus passe au premier champ une fois la lampe allumée (après l'apparition du formulaire)
  useEffect(() => { if (!on) return; const t = window.setTimeout(() => first.current?.focus({ preventScroll: true }), reducedMotion() ? 0 : 650); return () => window.clearTimeout(t); }, [on]);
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
    if (problems.email || problems.password || problems.terms) { setShake((n) => n + 1); return; }
    setBusy(true);
    try {
      if (reg) await register(email.trim(), password, name.trim(), terms); else await login(email.trim(), password);
      nav(from, { replace: true });
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Erreur inattendue");
      setShake((n) => n + 1);
    } finally { setBusy(false); }
  }

  return (
    <div className={`auth-scene ${on ? "lit" : ""}`}>
      <Molecule className="deco deco-a" size={150} /><Benzene className="deco deco-b" size={120} />
      <Link to="/" className="auth-back small">← Retour à l’accueil</Link>

      <div className="lamp-stage">
        <Lamp on={on} onToggle={() => setOn((v) => !v)} />
        <div className="lamp-cone" aria-hidden="true" />
      </div>

      <div className="auth-slot">
        <AnimatePresence initial={false} mode="wait">
          {!on ? (
            <motion.p key="hint" className="lamp-hint" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0, transition: { duration: 0.1 } }}>
              <Lightbulb size={17} aria-hidden="true" />
              <span>Cliquez sur la lampe ou tirez la cordelette pour {reg ? "créer votre compte" : "vous connecter"}.</span>
            </motion.p>
          ) : (
            <motion.form key="form" className="auth-card" onSubmit={submit} noValidate
              initial={{ opacity: 0, y: -14, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1, transition: { delay: reducedMotion() ? 0 : 0.35, duration: 0.35, ease: "easeOut" } }}
              exit={{ opacity: 0, y: -10, scale: 0.98, transition: { duration: 0.18 } }}>
              <motion.div key={shake} animate={shake ? { x: [0, -7, 7, -5, 5, 0] } : undefined} transition={{ duration: 0.4 }}>
                <div className="auth-brand"><Hygieia size={30} color="var(--primary)" /><span>Medi<b className="grad-text">Scan</b></span></div>

                <div className="seg" role="tablist" aria-label="Connexion ou inscription">
                  <button type="button" role="tab" aria-selected={!reg} className={!reg ? "on" : ""} onClick={() => go("login")}>Connexion</button>
                  <button type="button" role="tab" aria-selected={reg} className={reg ? "on" : ""} onClick={() => go("register")}>Inscription</button>
                </div>

                <h2>{reg ? "Créer votre compte" : "Bon retour"}</h2>
                <p className="muted small">{reg ? "Quelques secondes. Vos données de santé restent les vôtres." : "Connectez-vous pour retrouver vos médicaments."}</p>

                {reg && <label className="field">Prénom ou nom (facultatif)<input className="input" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" maxLength={80} /></label>}
                <label className="field">Adresse e-mail
                  <input ref={first} className={`input ${show_("email") ? "bad" : ""}`} type="email" inputMode="email" value={email} onChange={(e) => setEmail(e.target.value)} onBlur={() => setTouched((t) => ({ ...t, email: true }))}
                    autoComplete="email" aria-invalid={!!show_("email")} aria-describedby="e-email" />
                  <span id="e-email" className="field-err" role={show_("email") ? "alert" : undefined}>{show_("email")}</span>
                </label>
                <label className="field">Mot de passe{reg && " (8 caractères minimum)"}
                  <span className="pw">
                    <input className={`input ${show_("password") ? "bad" : ""}`} type={show ? "text" : "password"} value={password} onChange={(e) => setPassword(e.target.value)} onBlur={() => setTouched((t) => ({ ...t, password: true }))}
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
