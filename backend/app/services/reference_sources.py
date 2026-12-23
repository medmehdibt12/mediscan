"""Sources de référence pour PROPOSER des médicaments absents du catalogue.

Règles (voir docs/CATALOGUE.md) :
- Une source ne modifie jamais le catalogue : elle renvoie des `SourceRecord`, transformés en propositions à valider.
- Données ouvertes officielles, lues en LOCAL (fichiers téléchargés par le propriétaire du serveur). Aucune requête
  réseau, donc aucun nom de médicament ne quitte le serveur, et aucun scraping de pages web.
- Rien n'est inventé : un champ que la source ne donne pas reste vide (par ex. la classe thérapeutique).

Source implémentée : BDPM (Base de Données Publique des Médicaments, France, données ouvertes ANSM/HAS/UNCAM).
Fichiers : CIS_bdpm.txt (spécialités) et CIS_COMPO_bdpm.txt (composition), séparés par tabulations."""
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from rapidfuzz import fuzz, process

BDPM_PAGE = "https://base-donnees-publique.medicaments.gouv.fr/medicament/{cis}/extrait"
MIN_SCORE = 85
MAX_QUERY = 60


class SourceError(RuntimeError):
    """Source absente ou fichier au format inattendu."""


@dataclass
class SourceRecord:
    brand_name: str
    dci: str | None
    strength: str | None
    form: str | None
    source: str
    source_id: str
    url: str | None
    version: str | None
    score: float
    raw: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)


def fold(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s or "").lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def clean_query(q: str) -> str:
    """Nettoie le nom cherché : lettres, chiffres, espaces, tirets ; 60 caractères max. Jamais de ligne d'ordonnance."""
    q = re.split(r"[,:;(]| - ", str(q or ""))[0]                 # le nom seulement : jamais la posologie ni le reste de la ligne
    q = re.sub(r"[^\w\s\-µ.]", " ", q, flags=re.UNICODE)
    q = " ".join(re.sub(r"\s+", " ", q).strip().split()[:4])[:MAX_QUERY]
    if sum(c.isalpha() for c in q) < 3:
        raise ValueError("Nom trop court pour une recherche (3 lettres minimum).")
    return q


def _read(path: Path) -> list[list[str]]:
    data = path.read_bytes()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    return [ln.split("\t") for ln in text.splitlines() if ln.strip()]


def catalog_style_name(head: str) -> str:
    """'LOSEC 20 mg' -> 'Losec 20mg' (même écriture que le catalogue). Le relecteur peut corriger."""
    head = re.sub(r"(\d)\s+(mg|g|µg|mcg|ml|ui|%)", r"\1\2", head.strip(), flags=re.I)
    return " ".join(t.lower() if any(c.isdigit() for c in t) else t.capitalize() for t in head.split())


def _core(head: str) -> str:
    """Partie nom de marque (avant le premier mot contenant un chiffre), sans accents ni espaces."""
    words = []
    for w in head.split():
        if any(c.isdigit() for c in w):
            break
        words.append(w)
    return re.sub(r"\s+", "", fold(" ".join(words) or head))


class BdpmSource:
    name = "BDPM"

    def __init__(self, directory: str | Path):
        self.dir = Path(directory) if directory else None
        self._key = None
        self._entries: list[dict] = []
        self._compo: dict[str, list[tuple[str, str]]] = {}

    def _files(self):
        return self.dir / "CIS_bdpm.txt", self.dir / "CIS_COMPO_bdpm.txt"

    def available(self) -> bool:
        return bool(self.dir) and all(p.is_file() for p in self._files())

    def version(self) -> str | None:
        if not self.available():
            return None
        ts = self._files()[0].stat().st_mtime
        return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d")

    def _load(self):
        if not self.available():
            raise SourceError("Fichiers BDPM introuvables : définissez BDPM_DIR (voir docs/CATALOGUE.md).")
        spec, compo = self._files()
        key = (spec.stat().st_mtime, compo.stat().st_mtime)
        if key == self._key:
            return
        rows = _read(spec)
        if not rows or max(len(r) for r in rows) < 8:
            raise SourceError("CIS_bdpm.txt : format inattendu (8 colonnes ou plus attendues, séparées par tabulations).")
        entries = []
        for r in rows:
            if len(r) < 8 or not r[0].strip().isdigit():
                continue
            head = re.split(r",(?!\d)", r[1])[0].strip()          # virgule décimale conservée (« 0,33 mg/ml »)
            entries.append({"cis": r[0].strip(), "denomination": r[1].strip(), "head": head, "core": _core(head),
                            "form": r[2].strip(), "statut_amm": r[4].strip(), "commercialisation": r[6].strip(),
                            "titulaire": r[10].strip() if len(r) > 10 else ""})
        crows = _read(compo)
        if not crows or max(len(r) for r in crows) < 7:
            raise SourceError("CIS_COMPO_bdpm.txt : format inattendu (7 colonnes ou plus attendues).")
        comp: dict[str, list[tuple[str, str]]] = {}
        for r in crows:
            if len(r) >= 7 and r[6].strip() == "SA":                       # substance active seulement
                comp.setdefault(r[0].strip(), []).append((r[3].strip(), r[4].strip()))
        self._entries, self._compo, self._key = entries, comp, key

    def search(self, query: str, limit: int = 5) -> list[SourceRecord]:
        self._load()
        q = clean_query(query)
        qcore = _core(q)
        qdigits = re.sub(r"\D", "", " ".join(w for w in q.split() if any(c.isdigit() for c in w)))
        cores = [e["core"] for e in self._entries]
        hits = process.extract(qcore, cores, scorer=fuzz.ratio, limit=60, score_cutoff=MIN_SCORE)
        out, seen = [], set()
        for _, score, idx in hits:
            e = self._entries[idx]
            subs = []
            for n, d in self._compo.get(e["cis"], []):
                if n.lower() not in [s[0] for s in subs]:
                    subs.append((n.lower(), d))
            name = catalog_style_name(e["head"])
            if (name, e["form"]) in seen:
                continue
            seen.add((name, e["form"]))
            notes = []
            if len(subs) > 1:
                notes.append("Plusieurs substances actives : le catalogue actuel gère une seule DCI par médicament.")
            if not subs:
                notes.append("Composition absente de la source : DCI à renseigner par le relecteur.")
            if "abrog" in fold(e["statut_amm"]) or "archiv" in fold(e["statut_amm"]) or "suspend" in fold(e["statut_amm"]):
                notes.append(f"Statut d'autorisation : {e['statut_amm']}.")
            if "non commerc" in fold(e["commercialisation"]):
                notes.append("Spécialité non commercialisée selon la source.")
            digits = re.sub(r"\D", "", e["head"])
            if qdigits and qdigits not in digits:
                notes.append(f"Dosage cherché ({qdigits}) absent de cette fiche : vérifiez le dosage.")
            out.append((qdigits in digits if qdigits else True, score, SourceRecord(
                brand_name=name, dci=" + ".join(s[0] for s in subs) or None,
                strength=" / ".join(s[1] for s in subs if s[1]) or None, form=e["form"] or None,
                source=self.name, source_id=e["cis"], url=BDPM_PAGE.format(cis=e["cis"]), version=self.version(),
                score=round(float(score), 1), notes=notes,
                raw={"cis": e["cis"], "denomination": e["denomination"], "forme": e["form"],
                     "statut_amm": e["statut_amm"], "commercialisation": e["commercialisation"],
                     "titulaire": e["titulaire"], "substances_actives": [list(s) for s in subs]})))
        out.sort(key=lambda t: (t[0], t[1]), reverse=True)
        return [r for _, _, r in out[:limit]]


def get_sources(settings) -> list:
    return [BdpmSource(settings.bdpm_dir)]
