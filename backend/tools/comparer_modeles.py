"""Compare le TrOCR en place (AVANT) et un modèle candidat (APRÈS) selon des règles FIXÉES AVANT l'entraînement
(docs/COLLECTE_ECRITURE.md, section « Règles d'acceptation »). Ne modifie rien et ne remplace jamais un modèle.

    python -m tools.comparer_modeles --avant ..\\results\\avant_entrainement --apres ..\\results\\apres_<date> [--sortie fichier.json]

Chaque dossier contient les mesures du même modèle, sous ces noms :
  eval_real_resume.json   (tools.eval_real ... --out <dossier>\\eval_real)
  eval_noms.csv           (tools.eval_noms ... --out <dossier>\\eval_noms)
  dataset_v2\\resume.json  (tools.eval_trocr_lignes --data dataset_v2 --splits test,test_unseen --out <dossier>\\dataset_v2)
  ecriture\\resume.json    (tools.eval_trocr_lignes --data ecriture_reelle --splits val[,test] --out <dossier>\\ecriture)

BARRIÈRES (une seule qui échoue = modèle REFUSÉ) :
  eval_real : retrouvés >= avant, en trop <= avant, 0 erreur silencieuse, chaque champ (dosage, posologie, frequence, duree) >= avant
  noms imprimés (eval_noms) : lus exactement >= avant ; noms manuscrits : CER de TrOCR <= avant + 0,03
  dataset_v2 (test et test_unseen) : CER <= avant + 0,005 ; nombres exacts >= avant - 0,01 ; unités exactes >= avant - 0,01
AMÉLIORATION :
  série C (écriture de la collecte, textes jamais vus) : CER <= 0,5 x avant  (contrôle que l'entraînement fonctionne)
  série T (AUTRES personnes) : CER <= 0,7 x avant ET nombres exacts en hausse. Sans série T mesurée des deux côtés, le verdict
  reste « non validé sur d'autres écritures » : il ne peut pas être « accepté »."""
import argparse
import csv
import json
import sys
from pathlib import Path

TOL_CER_DATASET = 0.005
TOL_POINT = 0.01
TOL_NOMS_MANUSCRITS = 0.03
RATIO_C = 0.5
RATIO_T = 0.7
CHAMPS = ("dosage", "posologie", "frequence", "duree")


def _json(p: Path):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _noms_csv(p: Path):
    """Résumé de eval_noms.csv : {groupe: {n, exacts, cer_moyen}} pour TrOCR seul."""
    if not p.exists():
        return None
    with open(p, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    out = {}
    for g in ("manuscrite", "imprimee"):
        sel = [r for r in rows if r.get("ecriture") == g]
        vals = []
        for r in sel:
            try:
                vals.append(float(r["cer_trocr"]))
            except (KeyError, ValueError, TypeError):
                vals.append(1.0)                      # non lu = erreur maximale
        if sel:
            out[g] = {"n": len(sel), "exacts": sum(v == 0 for v in vals), "cer_moyen": sum(vals) / len(vals)}
    return out


def charger(dossier: Path) -> dict:
    d = Path(dossier)
    return {"real": _json(d / "eval_real_resume.json"), "noms": _noms_csv(d / "eval_noms.csv"),
            "dataset": _json(d / "dataset_v2" / "resume.json"), "ecriture": _json(d / "ecriture" / "resume.json")}


def _ligne(nom, ok, detail):
    return {"controle": nom, "ok": ok, "detail": detail}


def barrieres(a: dict, b: dict) -> list[dict]:
    res = []
    # --- eval_real
    ra, rb = a["real"], b["real"]
    if ra is None or rb is None:
        res.append(_ligne("eval_real", False, "mesure absente (avant ou après)"))
    else:
        res.append(_ligne("eval_real : médicaments retrouvés", rb["medicaments_retrouves"] >= ra["medicaments_retrouves"],
                          f"{ra['medicaments_retrouves']} -> {rb['medicaments_retrouves']} sur {rb['medicaments_attendus']}"))
        res.append(_ligne("eval_real : médicaments en trop", rb["medicaments_en_trop"] <= ra["medicaments_en_trop"],
                          f"{ra['medicaments_en_trop']} -> {rb['medicaments_en_trop']}"))
        res.append(_ligne("eval_real : erreurs silencieuses = 0", rb["erreurs_silencieuses_total"] == 0, f"{rb['erreurs_silencieuses_total']}"))
        for c in CHAMPS:
            ea, eb = ra["champs"][c]["exact"], rb["champs"][c]["exact"]
            res.append(_ligne(f"eval_real : {c} exact", eb >= ea, f"{ea:.0%} -> {eb:.0%}"))
    # --- noms
    na, nb = a["noms"], b["noms"]
    if na is None or nb is None:
        res.append(_ligne("noms (eval_noms)", False, "mesure absente (avant ou après)"))
    else:
        if "imprimee" in na:
            ea, eb = na["imprimee"]["exacts"], nb.get("imprimee", {}).get("exacts", 0)
            res.append(_ligne("noms imprimés lus exactement", eb >= ea, f"{ea}/{na['imprimee']['n']} -> {eb}/{nb.get('imprimee', {}).get('n', 0)}"))
        if "manuscrite" in na:
            ca, cb = na["manuscrite"]["cer_moyen"], nb.get("manuscrite", {}).get("cer_moyen", 1.0)
            res.append(_ligne("noms manuscrits (ordonnances) : CER TrOCR", cb <= ca + TOL_NOMS_MANUSCRITS,
                              f"{ca:.3f} -> {cb:.3f} (max {ca + TOL_NOMS_MANUSCRITS:.3f})"))
    # --- dataset_v2
    da, db = a["dataset"], b["dataset"]
    if da is None or db is None:
        res.append(_ligne("dataset_v2", False, "mesure absente (avant ou après)"))
    else:
        for sp in ("test", "test_unseen"):
            if sp not in da["splits"]:
                continue
            if sp not in db["splits"]:
                res.append(_ligne(f"dataset_v2 {sp}", False, "split non mesuré après"))
                continue
            xa, xb = da["splits"][sp], db["splits"][sp]
            res.append(_ligne(f"dataset_v2 {sp} : CER", xb["cer"] <= xa["cer"] + TOL_CER_DATASET,
                              f"{xa['cer']:.3f} -> {xb['cer']:.3f} (max {xa['cer'] + TOL_CER_DATASET:.3f})"))
            for cle, nom in (("nombres", "nombres exacts"), ("unites", "unités exactes")):
                if xa.get(cle) is None:
                    continue
                vb = xb.get(cle) or 0
                res.append(_ligne(f"dataset_v2 {sp} : {nom}", vb >= xa[cle] - TOL_POINT, f"{xa[cle]:.1%} -> {vb:.1%}"))
    return res


def ameliorations(a: dict, b: dict) -> tuple[list[dict], bool]:
    """(contrôles, T_mesuree)."""
    res, t_mesuree = [], False
    ea, eb = a["ecriture"], b["ecriture"]
    if ea is None or eb is None:
        return [_ligne("écriture de la collecte", False, "mesure absente (avant ou après)")], False
    if "val" in ea["splits"] and "val" in eb["splits"]:
        ca, cb = ea["splits"]["val"]["cer"], eb["splits"]["val"]["cer"]
        res.append(_ligne("série C : CER divisé par 2", cb <= RATIO_C * ca, f"{ca:.3f} -> {cb:.3f} (max {RATIO_C * ca:.3f})"))
    else:
        res.append(_ligne("série C", False, "val non mesuré des deux côtés"))
    if "test" in ea["splits"] and "test" in eb["splits"]:
        t_mesuree = True
        xa, xb = ea["splits"]["test"], eb["splits"]["test"]
        res.append(_ligne("série T (autres personnes) : CER -30 %", xb["cer"] <= RATIO_T * xa["cer"],
                          f"{xa['cer']:.3f} -> {xb['cer']:.3f} (max {RATIO_T * xa['cer']:.3f})"))
        if xa.get("nombres") is not None and xb.get("nombres") is not None:
            res.append(_ligne("série T : nombres exacts en hausse", xb["nombres"] > xa["nombres"], f"{xa['nombres']:.1%} -> {xb['nombres']:.1%}"))
    return res, t_mesuree


def verdict(bar, amel, t_mesuree) -> str:
    if not all(x["ok"] for x in bar):
        return "REFUSÉ : une barrière de non-régression échoue"
    if not all(x["ok"] for x in amel):
        return "REFUSÉ : l'amélioration attendue n'est pas atteinte"
    if not t_mesuree:
        return "NON VALIDÉ : aucune régression et la série C s'améliore, mais la série T (autres écritures) n'est pas mesurée"
    return "ACCEPTÉ : aucune régression et amélioration sur la série T (autres écritures)"


def comparer(avant: Path, apres: Path) -> dict:
    a, b = charger(avant), charger(apres)
    bar = barrieres(a, b)
    amel, t = ameliorations(a, b)
    return {"verdict": verdict(bar, amel, t), "barrieres": bar, "ameliorations": amel, "serie_T_mesuree": t}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--avant", required=True)
    ap.add_argument("--apres", required=True)
    ap.add_argument("--sortie")
    a = ap.parse_args(argv)
    r = comparer(Path(a.avant), Path(a.apres))
    print("BARRIÈRES DE NON-RÉGRESSION")
    for x in r["barrieres"]:
        print(f"  [{'OK ' if x['ok'] else 'ÉCHEC'}] {x['controle']} : {x['detail']}")
    print("AMÉLIORATION")
    for x in r["ameliorations"]:
        print(f"  [{'OK ' if x['ok'] else 'ÉCHEC'}] {x['controle']} : {x['detail']}")
    print("\nVERDICT :", r["verdict"])
    if a.sortie:
        Path(a.sortie).write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if r["verdict"].startswith(("ACCEPTÉ", "NON VALIDÉ")) else 1


if __name__ == "__main__":
    sys.exit(main())
