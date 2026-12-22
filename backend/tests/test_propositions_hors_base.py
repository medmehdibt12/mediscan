"""Écriture illisible : les marques importées (ANMPS, BDPM) sont proposées parmi les noms proches, et seulement proposées.
Choisir une proposition « hors base » enregistre un produit personnel non vérifié ; un nom inconnu reste refusé."""
from app import extraction
from app.services import ocr_fusion


def _avec_produits(noms):
    extraction.set_product_names(noms)


def test_nom_proche_propose_depuis_les_produits_importes():
    try:
        _avec_produits(["TOPLEXIL 0,33 mg/ml sirop"])
        voisins = ocr_fusion.neighbors("Toplnil")
        assert voisins and voisins[0]["name"] == "Toplexil" and voisins[0]["hors_base"] is True
        assert ocr_fusion.neighbors("Ordonnance") == []            # un mot du document n'est pas une proposition
    finally:
        extraction.set_product_names([])


def test_le_catalogue_passe_avant_les_marques_hors_base():
    try:
        _avec_produits(["DOLIPRAN sirop"])
        voisins = ocr_fusion.neighbors("Dolprane")
        assert voisins[0]["name"] == "Doliprane 1000mg" and not voisins[0].get("hors_base")
    finally:
        extraction.set_product_names([])


def test_choisir_une_proposition_hors_base_cree_un_produit_personnel(client, auth, fake_ocr):
    try:
        extraction.set_product_names(["TOPLEXIL 0,33 mg/ml sirop"])
        fake_ocr["lines"] = ["XYZQWV : 1 sachet le matin pendant 10 jours"]
        from conftest import png_bytes
        r = client.post("/scans", headers=auth, files={"file": ("o.png", png_bytes(), "image/png")})
        scan = r.json()
        item = scan["items"][0]
        ok = client.patch(f"/scans/{scan['id']}/items/{item['id']}", json={"drug_name": "Toplexil"}, headers=auth)
        assert ok.status_code == 200 and ok.json()["effective"]["perso"] and ok.json()["effective"]["drug_name"] == "Toplexil"
        assert [p["name"] for p in client.get("/products", headers=auth).json()["products"]] == ["Toplexil"]
        inconnu = client.patch(f"/scans/{scan['id']}/items/{item['id']}", json={"drug_name": "Nimportequoi"}, headers=auth)
        assert inconnu.status_code == 422                                   # un nom inconnu reste refusé
    finally:
        extraction.set_product_names([])
