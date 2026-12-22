import { motion } from "framer-motion";
import { Bell, CalendarClock, Lock, MessageCircle, ScanLine, ShieldCheck, UserCheck } from "lucide-react";
import { Link } from "react-router-dom";
import { Logo } from "../components/Art";
import { ScanDemo } from "../components/ScanDemo";
import { UserMenu } from "../components/UserMenu";
import { useAuth } from "../lib/auth";

const STEPS = [
  { icon: ScanLine, t: "Déposez l’ordonnance", d: "Photo ou PDF, par glisser-déposer. L’image est analysée puis jetée, jamais enregistrée." },
  { icon: UserCheck, t: "Vous vérifiez", d: "Chaque lecture a sa fiabilité. Ce qui est incertain doit être validé ou corrigé par vous." },
  { icon: CalendarClock, t: "Planning automatique", d: "Les prises se placent selon vos horaires de lever et de coucher." },
  { icon: Bell, t: "Alertes claires", d: "Doublons de substance, interactions documentées, doses maximales, allergies déclarées." },
];

export function Landing() {
  const { user } = useAuth();
  const cta = user ? { to: "/app", label: "Ouvrir mon espace" } : { to: "/inscription", label: "Commencer gratuitement" };
  return (
    <div className="land">
      <header className="land-nav">
        <div className="brand"><Logo /><span>Medi<b className="grad-text">Scan</b></span></div>
        <div className="row"><Link className="btn primary" to={cta.to}>{user ? "Mon espace" : "Commencer"}</Link><UserMenu /></div>
      </header>

      <section className="hero">
        <motion.div initial={{ opacity: 0, y: 24 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6 }}>
          <h1>Vos ordonnances,<br /><span className="grad-text">lues avec prudence.</span></h1>
          <p className="lead">MediScan lit votre ordonnance, vous montre ce qui est sûr et ce qui ne l’est pas, puis construit votre planning de prises et surveille les doublons et interactions. Rien n’est ajouté sans votre validation.</p>
          <div className="hero-actions">
            <Link className="btn primary lg" to={cta.to}>{cta.label}</Link>
            <a className="btn lg" href="#demo">Voir la démonstration</a>
          </div>
          <div className="pill-row">
            <span className="pill"><ShieldCheck size={14} /> Jamais de diagnostic</span>
            <span className="pill"><Lock size={14} /> Image non conservée</span>
            <span className="pill"><UserCheck size={14} /> Validation obligatoire</span>
          </div>
        </motion.div>
        <div id="demo" aria-label="Démonstration"><ScanDemo /></div>
      </section>

      <section className="section">
        <h2>Comment ça marche</h2>
        <p className="sub">Quatre étapes, et vous gardez la main à chacune.</p>
        <div className="steps">
          {STEPS.map((s, i) => (
            <motion.div key={s.t} className="step glass" initial={{ opacity: 0, y: 30 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true, margin: "-60px" }} transition={{ delay: i * 0.08 }}>
              <div className="ico"><s.icon size={22} /></div><h3>{s.t}</h3><p className="muted small">{s.d}</p>
            </motion.div>
          ))}
        </div>
      </section>

      <section className="section">
        <h2>Des principes de sécurité non négociables</h2>
        <p className="sub">Un outil de santé qui devine en silence est dangereux. MediScan préfère vous demander.</p>
        <div className="safety">
          <div className="glass"><ShieldCheck size={26} /><h3>Rien d’automatique</h3><p className="muted small">Une lecture incertaine ou deux lectures en désaccord bloquent la confirmation jusqu’à ce que vous tranchiez.</p></div>
          <div className="glass"><MessageCircle size={26} /><h3>Un assistant sourcé</h3><p className="muted small">MediSense répond uniquement à partir des données de votre dossier et de la base documentée, avec les sources affichées.</p></div>
          <div className="glass"><Lock size={26} /><h3>Vos données restent à vous</h3><p className="muted small">Export complet et suppression du compte en un clic. Le contenu des ordonnances n’est jamais écrit dans les journaux.</p></div>
        </div>
      </section>

      <footer className="foot">
        MediScan est un projet pédagogique d’aide à la décision. Il ne remplace ni un médecin ni un pharmacien et ne pose aucun diagnostic. L’exemple de la démonstration est fictif.
      </footer>
    </div>
  );
}
