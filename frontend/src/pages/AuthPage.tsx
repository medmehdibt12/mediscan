import { motion } from "framer-motion";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Logo } from "../components/Art";
import { AuthArt } from "../components/AuthArt";
import { useAuth } from "../lib/auth";

export function AuthPage({ mode }: { mode: "login" | "register" }) {
  const { login, register } = useAuth();
  const nav = useNavigate();
  const reg = mode === "register";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [terms, setTerms] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault(); setErr("");
    if (reg && password.length < 8) return setErr("Le mot de passe doit contenir au moins 8 caractères.");
    if (reg && !terms) return setErr("Vous devez accepter les conditions pour créer un compte.");
    setBusy(true);
    try {
      if (reg) await register(email.trim(), password, name.trim(), terms); else await login(email.trim(), password);
      nav("/app", { replace: true });
    } catch (x) { setErr(x instanceof Error ? x.message : "Erreur inattendue"); } finally { setBusy(false); }
  }

  return (
    <div className="auth">
      <motion.form className="auth-card glass" onSubmit={submit} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25 }}>
        <Link to="/" className="brand" style={{ marginBottom: "1.2rem" }}><Logo /><span>Medi<b className="grad-text">Scan</b></span></Link>
        <AuthArt ready={!!email && !!password && (!reg || (terms && password.length >= 8))} error={!!err} busy={busy} />
        <h2>{reg ? "Créer votre compte" : "Bon retour"}</h2>
        <p className="muted small">{reg ? "Quelques secondes. Vos données restent les vôtres." : "Connectez-vous pour retrouver vos médicaments."}</p>
        {reg && <label className="field">Prénom ou nom (facultatif)<input className="input" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" maxLength={80} /></label>}
        <label className="field">Adresse e-mail<input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" /></label>
        <label className="field">Mot de passe{reg && " (8 caractères minimum)"}<input className="input" type="password" required minLength={reg ? 8 : 1} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete={reg ? "new-password" : "current-password"} /></label>
        {reg && (
          <label className="checkline"><input type="checkbox" checked={terms} onChange={(e) => setTerms(e.target.checked)} />
            <span>Je comprends que MediScan est une aide à la décision qui ne remplace pas un professionnel de santé, et j’accepte le traitement de mes données de santé pour le fonctionnement du service.</span></label>
        )}
        {err && <p className="err-text" role="alert">{err}</p>}
        <button className="btn primary lg" style={{ width: "100%" }} disabled={busy}>{busy ? <span className="spinner" /> : reg ? "Créer mon compte" : "Se connecter"}</button>
        <p className="small muted" style={{ textAlign: "center", marginTop: "1rem" }}>
          {reg ? <>Déjà inscrit ? <Link to="/connexion">Connexion</Link></> : <>Pas encore de compte ? <Link to="/inscription">Inscription</Link></>}
        </p>
      </motion.form>
    </div>
  );
}
