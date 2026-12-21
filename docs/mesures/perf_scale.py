import os, sys, tempfile, time, random
db = os.path.join(tempfile.mkdtemp(), "scale.db")
os.environ.update(DATABASE_URL=f"sqlite:///{db}", JWT_SECRET="x" * 40, AUTO_CREATE_TABLES="true", ENV="dev")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "backend"))
from fastapi.testclient import TestClient
from app import database, models
from app.main import app
random.seed(1)
syl = ["ba","ci","do","fe","ga","lo","mi","na","pro","ra","su","ti","va","xo","zel"]
name = lambda: "".join(random.choice(syl) for _ in range(3)).capitalize()
with TestClient(app) as c:
    r = c.post("/auth/register", json={"email": "s@t.fr", "password": "motdepasse1", "accept_terms": True})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    conv = c.post("/chat/conversations", headers=h).json()["id"]
    def chat():
        t = time.perf_counter(); c.post(f"/chat/conversations/{conv}/messages", headers=h, json={"content": "Quelles interactions entre mes médicaments ?"}); return (time.perf_counter() - t) * 1000
    print("base actuelle (54 médicaments, 247 interactions) : %.0f ms par message" % min(chat() for _ in range(3)))
    for n_drugs, n_int in [(15000, 60000)]:
        with database.SessionLocal() as s:
            cur = s.query(models.Drug).count()
            s.bulk_save_objects([models.Drug(brand_name=name() + str(i), dci=name().lower(), strength="500 mg", form="comprimé", therapeutic_class="classe " + name()) for i in range(n_drugs - cur)])
            dcis = [d for (d,) in s.query(models.Drug.dci).limit(3000).all()]
            icur = s.query(models.Interaction).count()
            s.bulk_save_objects([models.Interaction(dci_a=random.choice(dcis), dci_b=random.choice(dcis), severity="mineure", message="Interaction de faible gravité (source : test)") for _ in range(n_int - icur)])
            s.commit()
        print(f"catalogue simulé ({n_drugs} médicaments, {n_int} interactions) : %.0f ms par message" % min(chat() for _ in range(2)))

    for name_, url in [("graph?scope=all", "/interactions/graph?scope=all"), ("analysis", "/interactions/analysis"), ("search catalog ?q=ba", "/medications/search/catalog?q=ba"), ("GET /drugs", "/drugs")]:
        t = time.perf_counter(); r = c.get(url, headers=h); print(f"{name_:24} {(time.perf_counter()-t)*1000:7.0f} ms  {len(r.content)/1024:9.0f} Ko  status={r.status_code}")
