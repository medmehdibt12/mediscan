"""Variantes de noms pour l'enrichissement : elles s'ajoutent après les noms connus et ne produisent jamais un nom d'anion seul."""
from app.services.enrichment_service import name_variants


def test_sel_retire_et_terminaison_anglaise():
    assert name_variants("rosuvastatine calcique") == ["rosuvastatine", "rosuvastatin"]
    assert name_variants("clavulanate de potassium") == ["clavulanate"]


def test_nom_colle_recolle():
    assert name_variants("diclofenacsodique") == ["diclofenac"]


def test_hydrate_et_sel_multiples():
    assert name_variants("esomeprasole magnesium trihydrate") == ["esomeprasole"]


def test_anion_en_tete_non_reduit():
    assert name_variants("chlorure de sodium") == []


def test_nom_simple_sans_sel():
    assert name_variants("metformine") == ["metformin"]
    assert name_variants("ibuprofène") == []


def test_terminaison_ine():
    assert name_variants("pregabaline") == ["pregabalin"]
    assert name_variants("amoxicilline") == ["amoxicillin"]


def test_identite_par_variante_reste_a_relire(client):
    """Une substance retrouvée seulement par une variante de son nom local passe en relecture humaine, jamais en `imported`."""
    import httpx

    from app import models
    from app.connectors.http import Fetcher
    from app.database import SessionLocal
    from app.services import enrichment_service as es
    from app.services import knowledge_service as ks

    def handler(req):
        url = str(req.url)
        if "rxcui.json" in url:
            trouve = req.url.params.get("name") == "diclofenac"
            return httpx.Response(200, json={"idGroup": {"rxnormId": ["3355"]} if trouve else {}})
        if "/rxcui/3355/properties" in url:
            return httpx.Response(200, json={"properties": {"rxcui": "3355", "name": "diclofenac", "tty": "IN"}})
        return httpx.Response(404)

    with SessionLocal() as db:
        ref = db.query(models.RefSource).first()
        s = models.Substance(key=ks.key("diclofenacsodique"), name="diclofenacsodique", source_id=ref.id, reliability=ref.reliability)
        db.add(s)
        db.commit()
        es.enrich_substance(db, s, Fetcher(db, client=httpx.Client(transport=httpx.MockTransport(handler))), sources=("rxnorm",))
        x = db.query(models.SubstanceXref).filter_by(substance_id=s.id, id_type="rxcui").one()
        assert x.value == "3355" and x.match == "alias"
