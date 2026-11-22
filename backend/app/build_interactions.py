from pathlib import Path
import difflib
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DD_DIR = ROOT / "data" / "interactions" / "ddinter"
MAP_FILE = ROOT / "data" / "interactions" / "dci_map.csv"
SEED_FILE = ROOT / "data" / "interactions" / "interactions_seed.csv"
OUT_FILE = ROOT / "data" / "interactions" / "interactions_v1.csv"

LEVELS = {"major": "majeure", "moderate": "modérée", "minor": "mineure"}
RANK = {"majeure": 3, "modérée": 2, "mineure": 1}
MESSAGES = {
    "majeure": "Association à risque élevé : demander l'avis d'un pharmacien ou d'un médecin avant la prise (source : DDInter)",
    "modérée": "Association à surveiller : demander conseil à un pharmacien ou à un médecin (source : DDInter)",
    "mineure": "Interaction de faible gravité (source : DDInter)",
}


def load_ddinter():
    files = sorted(DD_DIR.glob("*.csv"))
    if not files:
        raise SystemExit(f"Aucun fichier CSV trouvé dans {DD_DIR}")
    frames = []
    for f in files:
        df = pd.read_csv(f, encoding="utf-8-sig")
        df.columns = [c.strip().lower() for c in df.columns]
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    print("Fichiers lus        :", len(files))
    print("Colonnes DDInter    :", list(df.columns))
    for col in ("drug_a", "drug_b", "level"):
        if col not in df.columns:
            raise SystemExit(
                f"Colonne '{col}' introuvable. Envoie-moi la liste des colonnes affichée ci-dessus."
            )
    for col in ("drug_a", "drug_b", "level"):
        df[col] = df[col].astype(str).str.strip().str.lower()
    return df


def main():
    df = load_ddinter()

    dmap = pd.read_csv(MAP_FILE, encoding="utf-8")
    en_to_fr = {r.dci_en.strip().lower(): r.dci.strip().lower() for r in dmap.itertuples()}

    names = set(df["drug_a"]) | set(df["drug_b"])
    print("\n--- Noms anglais non trouvés dans DDInter ---")
    missing = [en for en in en_to_fr if en not in names]
    if not missing:
        print("Aucun, tous les noms sont trouvés.")
    for en in missing:
        close = difflib.get_close_matches(en, list(names), n=3, cutoff=0.6)
        print(f"  {en}  ->  propositions : {close}")

    sub = df[df["drug_a"].isin(en_to_fr) & df["drug_b"].isin(en_to_fr)].copy()
    sub["severity"] = sub["level"].map(LEVELS)
    sub = sub.dropna(subset=["severity"])

    pairs = {}
    for r in sub.itertuples():
        a, b = en_to_fr[r.drug_a], en_to_fr[r.drug_b]
        if a == b:
            continue
        key = frozenset((a, b))
        if key not in pairs or RANK[r.severity] > RANK[pairs[key][2]]:
            pairs[key] = (a, b, r.severity, MESSAGES[r.severity])

    # Tes interactions écrites à la main ont priorité (messages plus précis)
    seed = pd.read_csv(SEED_FILE, encoding="utf-8")
    for r in seed.itertuples():
        a, b = r.dci_a.strip().lower(), r.dci_b.strip().lower()
        pairs[frozenset((a, b))] = (a, b, r.severity, r.message)

    out = pd.DataFrame(pairs.values(), columns=["dci_a", "dci_b", "severity", "message"])
    out = out.sort_values(["severity", "dci_a", "dci_b"]).reset_index(drop=True)
    out.to_csv(OUT_FILE, index=False, encoding="utf-8")

    print("\n--- Résultat ---")
    print("Couples trouvés :", len(out))
    print(out["severity"].value_counts().to_string())
    print("Fichier créé    :", OUT_FILE)


if __name__ == "__main__":
    main()