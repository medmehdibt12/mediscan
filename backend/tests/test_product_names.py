"""Les marques des produits importés (ANMPS, BDPM) sont reconnues à l'OCR, mais restent « hors base » : pas d'interactions."""
from app import extraction
from app import models_knowledge as mk
from app.services import catalog, ocr_fusion


def _reset():
    extraction.set_product_names([])


def test_marque_importee_reconnue_hors_base():
    try:
        assert extraction.match_drug("Augmentin 1 g") is None
        extraction.set_product_names(["AUGMENTIN 1 g/125 mg Pdre pour suspension", "ZYRTEC 10 mg cp"])
        nom, score, _ok, _digits = extraction.match_drug("Augmentin 1 g")
        assert nom == "Augmentin" and score >= 99
        assert nom in extraction.LEXIQUE_SEUL            # hors base : aucune vérification d'interactions
        assert ocr_fusion.tier({"nom": nom, "score": score, "dosage_ok": True}) == "hors_base"
    finally:
        _reset()


def test_le_catalogue_gagne_sur_un_produit_importe():
    try:
        extraction.set_product_names(["DOLIPRANE 500 mg comprimé"])
        nom, _s, _ok, _d = extraction.match_drug("Doliprane 1000 mg")
        assert nom == "Doliprane 1000mg" and nom not in extraction.LEXIQUE_SEUL
    finally:
        _reset()


def test_les_en_tetes_ne_sont_pas_des_medicaments():
    try:
        extraction.set_product_names(["AUGMENTIN 1 g", "ZYRTEC 10 mg", "MUCOLYSE 200 mg"])
        for t in ["Centre Medical Ibn Sena", "Dr. Trabelsi", "Médecin généraliste", "Ordonnance :", "pendant 7 jours", "1 cp si douleur"]:
            assert extraction.match_drug(t) is None, t
    finally:
        _reset()


def test_reload_matcher_ignore_les_produits_a_relire(client):
    from app.database import SessionLocal
    db = SessionLocal()
    try:
        src = mk.RefSource(code="test-src", name="test")
        db.add(src)
        db.flush()
        db.add_all([
            mk.Product(name="AUGMENTIN 1 g", key="augmentin", source_id=src.id, validation_status=mk.IMPORTED),
            mk.Product(name="TOPLEXIL sirop", key="toplexil", source_id=src.id, validation_status=mk.PENDING),
        ])
        db.commit()
        catalog.reload_matcher(db)
        assert extraction.match_drug("Augmentin 1 g")
        assert extraction.match_drug("Toplexil sirop") is None
    finally:
        db.close()
        _reset()
