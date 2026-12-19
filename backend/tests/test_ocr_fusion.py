"""Fusion TrOCR + EasyOCR par zone, confiance par champ, matching sécurisé, bout en bout via /scans."""
from conftest import png_bytes

from app.services.ocr_fusion import fuse, looks_hallucinated


def Z(tr=None, ez=None, ct=0.95, ce=0.9, kind="texte"):
    return {"box": [0, 0, 100, 10], "kind": kind,
            "trocr": {"text": tr, "conf": ct} if tr is not None else None,
            "easyocr": {"text": ez, "conf": ce} if ez is not None else None}


LOSEC = "– LOSEC 20 mg, 1 gélule le matin pendant 1 mois"


def one(*zs):
    items = fuse(list(zs))
    assert len(items) == 1, items
    return items[0]


def st(it):
    return {k: v["status"] for k, v in it["fields"].items()}


# ---- 3. fusion : les deux lectures servent, les désaccords sont signalés ----
def test_accord_des_deux_moteurs_tout_ok():
    it = one(Z(LOSEC, LOSEC))
    assert st(it) == {"nom": "ok", "dose": "ok", "frequence": "ok", "duree": "ok"}
    assert it["nom"] == "Losec 20mg" and not it["a_confirmer"]
    assert all(it["fields"][f]["confidence"] >= 0.93 for f in it["fields"])


def test_desaccord_aucune_valeur_retenue_deux_lectures_gardees():
    it = one(Z(LOSEC, "– LOSEC 20 mg, 1 gélule le soir pendant 1 mois"))
    f = it["fields"]["frequence"]
    assert f["status"] == "conflict" and f["value"] is None
    assert f["conflicts"] == {"trocr": "le matin", "easyocr": "le soir"}
    assert f["readings"] == {"trocr": "le matin", "easyocr": "le soir"}
    assert f["confidence"] < 0.2 and it["a_confirmer"] and "Désaccord" in it["note"]
    assert st(it)["dose"] == "ok" and st(it)["duree"] == "ok"                   # le reste n'est pas contaminé


def test_un_moteur_muet_sur_un_champ_donne_incertain_pas_ok():
    it = one(Z(LOSEC, "– LOSEC 20 mg, 1 gélule le matin"))
    d = it["fields"]["duree"]
    assert d["status"] == "uncertain" and d["value"] == "1 mois" and d["source"] == "trocr"
    assert 0.45 <= d["confidence"] <= 0.75


def test_chaque_champ_a_sa_propre_confiance():
    it = one(Z(LOSEC, "– LOSEC 20 mg, 1 gélule le soir"))
    conf = {k: v["confidence"] for k, v in it["fields"].items()}
    assert len({conf["nom"], conf["frequence"], conf["duree"]}) == 3
    assert st(it) == {"nom": "ok", "dose": "ok", "frequence": "conflict", "duree": "uncertain"}


def test_confiance_basse_du_trocr_degrade_ok_en_incertain():
    it = one(Z(LOSEC, LOSEC, ct=0.2))
    assert st(it)["nom"] == "uncertain" and st(it)["dose"] == "uncertain" and it["fields"]["dose"]["confidence"] <= 0.7
    assert "peu fiable" in it["note"]


def test_les_valeurs_ne_sont_pas_inventees_si_les_deux_se_taisent():
    it = one(Z("LOSEC 20 mg", "LOSEC 20 mg"))
    assert st(it)["frequence"] == "missing" and it["fields"]["frequence"]["value"] is None


def test_zone_signature_jamais_lue_ni_fusionnee():
    zs = [Z(LOSEC, LOSEC), Z("Impict hocrOMIMIM 5mg 1 fois par jours par jours", None, ct=0.3, kind="signature")]
    items = fuse(zs)
    assert len(items) == 1 and items[0]["nom"] == "Losec 20mg"


def test_hallucination_signalee():
    assert looks_hallucinated("Impict hocrOMIMIM 1 fois par jours par jours")
    assert not looks_hallucinated(LOSEC)
    it = one(Z("LOSEC 20 mg 1 fois par jours par jours", "LOSEC 20 mg 1 fois par jours par jours"))
    assert it["fields"]["nom"]["status"] == "uncertain" and "suspecte" in it["note"]


def test_une_ligne_par_zone_deux_medicaments_deux_items():
    items = fuse([Z(LOSEC, LOSEC), Z("Doliprane 1000mg : 1 comprimé, 3 fois/jour, 5 jours", "Doliprane 1000mg : 1 comprimé, 3 fois/jour, 5 jours")])
    assert [i["nom"] for i in items] == ["Losec 20mg", "Doliprane 1000mg"]


def test_un_seul_moteur_disponible_fonctionne():
    it = one(Z(None, LOSEC))
    assert it["moteurs"] == ["easyocr"] and st(it)["nom"] == "ok" and st(it)["frequence"] == "uncertain"
    it = one(Z(LOSEC, None))
    assert it["moteurs"] == ["trocr"] and st(it)["frequence"] == "uncertain"


# ---- 4. matching sécurisé ----
def test_ressemblance_approximative_jamais_presélectionnée():
    it = one(Z("Doliprene 1000mg 1 comprimé le matin", "Doliprene 1000mg 1 comprimé le matin"))
    n = it["fields"]["nom"]
    assert it["nom"] is None and n["status"] == "to_choose" and n["value"] is None
    assert any(c["name"].startswith("Doliprane") for c in it["candidates"])
    assert n["confidence"] < 0.5


def test_noms_exacts_contradictoires_conflit():
    it = one(Z("LOSEC 20 mg 1 gélule le matin", "DOLIPRANE 1000mg 1 comprimé le matin"))
    n = it["fields"]["nom"]
    assert n["status"] == "conflict" and it["nom"] is None
    assert set(n["conflicts"].values()) == {"Losec 20mg", "Doliprane 1000mg"}


def test_un_exact_un_approximatif_ne_choisit_pas_l_approximatif():
    it = one(Z("LOSEC 20 mg 1 gélule le matin", "LOSAC 20 mg 1 gélule le matin"))
    assert it["nom"] == "Losec 20mg" and it["fields"]["nom"]["status"] == "uncertain"      # exact d'un seul moteur : à vérifier


def test_nom_hors_catalogue_non_selectionnable():
    it = one(Z("DROPERIDOL 40MG : 2 comprimés, x2/j, 5 jours", "DROPERIDOL 40MG : 2 comprimés, x2/j, 5 jours"))
    assert it["nom"] is None and it["fields"]["nom"]["status"] == "hors_base" and "absent de la base" in it["note"]


def test_nom_inconnu_missing_ou_a_choisir():
    it = one(Z("– LACTIBIANE, 1 sachet le matin pendant 10 jours", "– LACTIBIANE, 1 sachet le matin pendant 10 jours"))
    assert it["nom"] is None and it["fields"]["nom"]["status"] in ("to_choose", "missing")
    assert it["fields"]["dose"]["value"] == "1 sachet"                                        # les autres champs sont quand même lus


# ---- de bout en bout ----
def test_scan_deux_moteurs_en_desaccord_et_signature(client, auth, fake_ocr):
    fake_ocr["lines"] = [LOSEC, "Impict hocrOMIMIM 5mg"]
    fake_ocr["details"] = [{"text": "– LOSEC 20 mg, 1 gélule le soir pendant 1 mois", "conf": 0.95},
                           {"text": "Impict hocrOMIMIM 5mg 1 fois par jours par jours", "conf": 0.3}]
    fake_ocr["kinds"] = {1: "signature"}
    r = client.post("/scans", headers=auth, files={"file": ("o.png", png_bytes(), "image/png")}).json()
    assert len(r["items"]) == 1                                                                 # la signature n'a pas créé de médicament
    it = r["items"][0]
    assert it["fields"]["frequence"]["status"] == "conflict" and it["fields"]["nom"]["status"] == "ok"
    assert r["quality"][0]["pretraitement"] is not None
    rep = client.get(f"/scans/{r['id']}/report", headers=auth).json()
    assert {"item_id": it["id"], "champ": "frequence", "statut": "conflict", "conflits": {"trocr": "le soir", "easyocr": "le matin"}} in rep["champs_incertains"]


def test_scan_nom_approximatif_non_confirmable_sans_choix(client, auth, fake_ocr):
    fake_ocr["lines"] = ["Doliprene 1000mg 1 comprimé le matin"]
    r = client.post("/scans", headers=auth, files={"file": ("o.png", png_bytes(), "image/png")}).json()
    it = r["items"][0]
    assert it["drug_name"] is None and it["fields"]["nom"]["status"] == "to_choose" and it["candidates"]
    c = client.post(f"/scans/{r['id']}/confirm", headers=auth, json={"item_ids": [it["id"]]})
    assert c.status_code == 422
    rep = client.get(f"/scans/{r['id']}/report", headers=auth).json()
    assert any(u["champ"] == "nom" and u["statut"] == "to_choose" for u in rep["champs_incertains"])
    # le choix de l'utilisateur est explicite, puis la confirmation passe
    ok = client.patch(f"/scans/{r['id']}/items/{it['id']}", headers=auth, json={"drug_name": it["candidates"][0]["name"]})
    assert ok.status_code == 200
    assert client.post(f"/scans/{r['id']}/confirm", headers=auth, json={"item_ids": [it["id"]]}).status_code in (200, 201)


def test_ancienne_route_garde_sa_forme(client, fake_ocr):
    r = client.post("/prescriptions/scan", files={"file": ("o.png", png_bytes(), "image/png")}).json()
    m = r["medicaments"][0]
    assert set(m) >= {"nom_lu", "nom", "dose", "frequence", "duree", "a_confirmer", "note"} and r["necessite_confirmation"]
    assert r["items"][0]["fields"]["nom"]["status"] in ("ok", "uncertain")


# ---- cas réel : TrOCR perdu sur une ligne surlignée, EasyOCR lit presque juste ----
def test_lecture_illisible_ecartee_ses_valeurs_ne_polluent_pas_le_bon_medicament():
    it = one(Z("MAGIC 100MGIM 3MG 1 comprimé 3 comprimés", "AMOXICILLINE 500 mg, CLAMOXYL 500 ms , 2 gélulcs motin 0t soit", ct=0.3, ce=0.45))
    assert it["nom"] == "Clamoxyl 500mg" and "Même substance" in it["note"]                           # « amoxicilline, Clamoxyl » = 1 prise
    assert it["fields"]["dose"]["value"] is None and it["fields"]["dose"]["status"] == "missing"     # pas « 1 comprimé » du TrOCR
    assert it["fields"]["nom"]["readings"]["trocr"] is None and "illisible" in it["note"] and "écartée" in it["note"]


def test_lecture_trocr_confiante_mais_differente_n_est_pas_ecartee():
    it = one(Z("MAGIC 100MGIM 3MG 1 comprimé", "LOSEC 20 mg, 1 gélule le matin", ct=0.9, ce=0.9))
    assert it["fields"]["dose"]["status"] == "conflict"                                               # confiant : on ne tranche pas à sa place


def test_seuil_easyocr_distinct_de_celui_du_trocr():
    it = one(Z(LOSEC, LOSEC, ct=0.9, ce=0.45))                                                        # 0,45 : normal pour EasyOCR
    assert "peu fiable" not in (it["note"] or "") and st(it)["nom"] == "ok"
    it = one(Z(LOSEC, LOSEC, ct=0.9, ce=0.1))
    assert "peu fiable (easyocr)" in it["note"]


def test_propositions_de_noms_sans_bruit():
    it = one(Z("LaCTBIONE, 1 sachet le matin pendant 10 jours", "LaCTBIONE, 1 sachet le matin pendant 10 jours"))
    assert all(c["score"] >= 70 for c in it["candidates"]) and it["nom"] is None


def test_deux_noms_meme_substance_une_seule_prise_meme_si_la_consigne_est_illisible():
    it = one(Z(None, "AMOXICILLINE 500 mg, CLAMOXYL 500 ms , 2 gélulcs motin 0t soit"))
    assert it["nom"] == "Clamoxyl 500mg" and "Même substance" in it["note"]


def test_deux_marques_meme_substance_restent_deux_prises():
    items = fuse([Z(None, "Doliprane 1000mg, Efferalgan 500mg")])
    assert sorted(i["nom"] for i in items) == ["Doliprane 1000mg", "Efferalgan 500mg"] and all(i["a_confirmer"] for i in items)
