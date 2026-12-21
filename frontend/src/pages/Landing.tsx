import { motion } from "framer-motion";
import { Bell, CalendarClock, GripHorizontal, Lock, MessageCircle, ScanLine, ShieldCheck, UserCheck } from "lucide-react";
import { Link } from "react-router-dom";
import { Bottle, CalendarArt, Capsule, Logo, Prescription, Shield, Tablet } from "../components/Art";
import { FloatingField, type FloatItem } from "../components/Floating";
import { ScanDemo } from "../components/ScanDemo";
import { ThemeToggle } from "../components/ThemeToggle";
import { useAuth } from "../lib/auth";

const ITEMS: FloatItem[] = [
  { id: "rx", x: 30, y: 14, depth: 0.5, rot: -6, delay: 0, label: "Ordonnance", node: <Prescription size={170} /> },
  { id: "cap", x: 6, y: 6, depth: 1.2, rot: 12, delay: 1, label: "Gélule", node: <Capsule size={130} /> },
  { id: "bot", x: 66, y: 4, depth: 0.9, rot: 8, delay: 2, label: "Flacon", node: <Bottle size={130} /> },
  { id: "shield", x: 70, y: 52, depth: 1.5, rot: -8, delay: 3, label: "Bouclier", node: <Shield size={120} /> },
  { id: "cal", x: 4, y: 52, depth: 0.7, rot: 6, delay: 4, label: "Calendrier", node: <CalendarArt size={130} /> },
  { id: "tab", x: 44, y: 70, depth: 1.1, rot: 0, delay: 5, label: "Comprimé", node: <Tablet size={92} /> },
];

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
        <div className="row"><ThemeToggle />{!user && <Link className="btn ghost" to="/connexion">Connexion</Link>}<Link className="btn primary" to={cta.to}>{user ? "Mon espace" : "Inscription"}</Link></div>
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
        <div className="stage">
          <FloatingField items={ITEMS} />
          <div className="hint-drag"><GripHorizontal size={14} /> Attrapez les objets et lancez-les</div>
        </div>
      </section>

      <section className="section" id="demo">
        <h2>Le parcours, <span className="grad-text">en 13 secondes</span></h2>
        <p className="sub">Un exemple fictif animé : lecture ligne par ligne, vérification de ce qui est incertain, confirmation. Vous pouvez le mettre en pause et le faire défiler.</p>
        <ScanDemo />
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
        <h2>Des principes de sécurité <span className="grad-text">non négociables</span></h2>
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
