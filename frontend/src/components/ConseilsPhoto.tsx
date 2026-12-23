import { Frame, Hand, Smartphone, Sun } from "lucide-react";

const CONSEILS = [
  { icone: Frame, titre: "Toute la feuille", texte: "Les quatre coins sont visibles." },
  { icone: Sun, titre: "Bonne lumière", texte: "Sans ombre ni reflet." },
  { icone: Hand, titre: "Sans bouger", texte: "Le texte est net à l’écran." },
  { icone: Smartphone, titre: "Bien au-dessus", texte: "Téléphone à plat, feuille posée." },
];
export function ConseilsPhoto() {
  return (
    <section className="conseils" aria-label="Conseils pour réussir la photo">
      <h3>Pour une bonne photo</h3>
      <ul>{CONSEILS.map((c) => <li key={c.titre}><c.icone size={22} aria-hidden="true" /><div><strong>{c.titre}</strong><span className="small muted">{c.texte}</span></div></li>)}</ul>
    </section>
  );
}
