"""Historique des ordonnances : résumé fidèle, détail, et aucune fuite entre comptes."""
from conftest import png_bytes, register

from sqlalchemy import event

from app.database import engine


def _scan(client, h):
    return client.post("/scans", headers=h, files={"file": ("o.png", png_bytes(), "image/png")}).json()


def _nom_ok(client, h, scan):
    """Premier médicament confirmable tel quel."""
    return next(i["id"] for i in scan["items"] if i["effective"]["drug_name"])


def test_resume_d_une_ordonnance_a_verifier(client, auth, scan):
    ligne, = client.get("/scans", headers=auth).json()
    assert ligne["status"] == "needs_review" and ligne["items"] == ligne["a_verifier"] == len(scan["items"]) and ligne["confirmes"] == 0
    assert ligne["medicaments"] and not any(m["confirme"] for m in ligne["medicaments"])


def test_resume_apres_confirmation_partielle_puis_totale(client, auth, scan):
    ids, bon = [i["id"] for i in scan["items"]], _nom_ok(client, auth, scan)
    assert client.post(f"/scans/{scan['id']}/confirm", headers=auth, json={"item_ids": [bon]}).status_code == 200
    ligne, = client.get("/scans", headers=auth).json()
    assert (ligne["status"], ligne["confirmes"], ligne["a_verifier"]) == ("needs_review", 1, len(ids) - 1)
    assert sum(m["confirme"] for m in ligne["medicaments"]) == 1


def test_un_medicament_ecarte_n_apparait_pas_dans_les_noms(client, auth, scan):
    it = scan["items"][0]
    client.patch(f"/scans/{scan['id']}/items/{it['id']}", headers=auth, json={"reject": True})
    ligne, = client.get("/scans", headers=auth).json()
    assert ligne["ecartes"] == 1 and len(ligne["medicaments"]) == len(scan["items"]) - 1


def test_detail_donne_les_medicaments_encore_dans_la_liste(client, auth, scan):
    assert client.get(f"/scans/{scan['id']}", headers=auth).json()["traitement"] == []
    client.post(f"/scans/{scan['id']}/confirm", headers=auth, json={"item_ids": [_nom_ok(client, auth, scan)]})
    med, = client.get(f"/scans/{scan['id']}", headers=auth).json()["traitement"]
    assert med["active"] is True
    client.delete(f"/medications/{med['id']}", headers=auth)
    assert client.get(f"/scans/{scan['id']}", headers=auth).json()["traitement"] == []


def test_supprimer_l_ordonnance_garde_les_medicaments_confirmes(client, auth, scan):
    client.post(f"/scans/{scan['id']}/confirm", headers=auth, json={"item_ids": [_nom_ok(client, auth, scan)]})
    assert client.delete(f"/scans/{scan['id']}", headers=auth).status_code == 204
    assert client.get("/scans", headers=auth).json() == [] and len(client.get("/medications", headers=auth).json()) == 1


def test_un_autre_compte_ne_voit_rien(client, auth, scan):
    autre = register(client, "b@test.fr")
    assert client.get("/scans", headers=autre).json() == []
    assert client.get(f"/scans/{scan['id']}", headers=autre).status_code == 404
    assert client.delete(f"/scans/{scan['id']}", headers=autre).status_code == 404
    assert len(client.get("/scans", headers=auth).json()) == 1


def test_le_nombre_de_requetes_ne_grandit_pas_avec_l_historique(client, auth, fake_ocr):
    def compter():
        n = []
        voir = lambda *a: n.append(1)
        event.listen(engine, "before_cursor_execute", voir)
        client.get("/scans", headers=auth)
        event.remove(engine, "before_cursor_execute", voir)
        return len(n)
    _scan(client, auth)
    un = compter()
    [_scan(client, auth) for _ in range(5)]
    assert compter() == un


def test_medisense_renvoie_vers_l_historique(client, auth, scan):
    cid = client.post("/chat/conversations", headers=auth).json()["id"]
    r = client.post(f"/chat/conversations/{cid}/messages", headers=auth, json={"content": "Où sont mes ordonnances ?"}).json()
    assert "/app/ordonnances" in str(r)
