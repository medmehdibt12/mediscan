"""Choix du meilleur point de contrôle d'après le journal d'entraînement (Python pur : testable sans torch).

Pourquoi ici et pas dans `load_best_model_at_end` : sur la version récente de transformers utilisée dans Colab, le
rechargement du meilleur point par le Trainer signale des clés « manquantes » et « inattendues » sur tout l'encodeur
(les points de contrôle sont écrits avec les noms de poids historiques, le rechargement interne attend les nouveaux).
Quand le meilleur point n'est pas le dernier, l'encodeur resterait alors celui du DERNIER pas : un modèle hybride.
`train_trocr.py` garde donc tous les points de contrôle, choisit ici le meilleur et le recharge avec `from_pretrained`
(qui convertit correctement), puis re-mesure le modèle rechargé."""


def choisir_point(log_history, cle_primaire, cle_garde=None, ref_garde=0.0, tolerance=0.005):
    """Renvoie (meilleur, points).

    Un point = un pas d'évaluation où le jeu principal (et le jeu de garde, s'il y en a un) ont été mesurés.
    Sélection = CER du jeu principal, +1 si le CER du jeu de garde dépasse `ref_garde + tolerance` : un point qui
    respecte la garde passe donc toujours avant un point qui ne la respecte pas. Égalité : le pas le plus précoce."""
    par_pas = {}
    for h in log_history:
        if "step" not in h:
            continue
        for cle in (cle_primaire, cle_garde):
            if cle and cle in h:
                par_pas.setdefault(int(h["step"]), {})[cle] = float(h[cle])
    points = []
    for pas, v in sorted(par_pas.items()):
        if cle_primaire not in v or (cle_garde and cle_garde not in v):
            continue
        depasse = bool(cle_garde) and v[cle_garde] > ref_garde + tolerance
        points.append({"step": pas, "primaire": v[cle_primaire], "garde": v.get(cle_garde),
                       "garde_respectee": not depasse, "selection": v[cle_primaire] + (1.0 if depasse else 0.0)})
    if not points:
        raise ValueError(f"aucune évaluation « {cle_primaire} » dans le journal d'entraînement")
    return min(points, key=lambda p: (p["selection"], p["step"])), points
