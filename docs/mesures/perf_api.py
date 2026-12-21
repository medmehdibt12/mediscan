import os, sys, tempfile, time, statistics as st
db = os.path.join(tempfile.mkdtemp(), "perf.db")
os.environ.update(DATABASE_URL=f"sqlite:///{db}", JWT_SECRET="x" * 40, AUTO_CREATE_TABLES="true", ENV="dev")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "backend"))
from fastapi.testclient import TestClient
from sqlalchemy import event
from app import database, models
from app.main import app
with TestClient(app) as c:
    r = c.post("/auth/register", json={"email": "p@t.fr", "password": "motdepasse1", "accept_terms": True})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    with database.SessionLocal() as s:
        drugs = s.query(models.Drug).limit(12).all()
        uid = s.query(models.User).first().id
        for i, d in enumerate(drugs):
            s.add(models.UserMedication(user_id=uid, drug_name=d.brand_name, dci=d.dci, dose="1 comprimé", frequence="matin et soir" if i % 2 else "le matin", duree="10 jours"))
        s.commit(); print("drugs in catalogue:", s.query(models.Drug).count(), "| meds seeded:", len(drugs))
    eng = database.engine; n = {"q": 0}
    event.listen(eng, "before_cursor_execute", lambda *a, **k: n.__setitem__("q", n["q"] + 1))
    conv = c.post("/chat/conversations", headers=h).json()["id"]
    cases = [
        ("GET /medications", lambda: c.get("/medications", headers=h)),
        ("GET /interactions/analysis", lambda: c.get("/interactions/analysis", headers=h)),
        ("GET /interactions/graph?scope=mine", lambda: c.get("/interactions/graph?scope=mine", headers=h)),
        ("GET /interactions/graph?scope=all", lambda: c.get("/interactions/graph?scope=all", headers=h)),
        ("GET /schedule?view=week", lambda: c.get("/schedule?view=week", headers=h)),
        ("GET /schedule?view=month", lambda: c.get("/schedule?view=month", headers=h)),
        ("GET /schedule/timeline", lambda: c.get("/schedule/timeline", headers=h)),
        ("GET /medications/search/catalog?q=par", lambda: c.get("/medications/search/catalog?q=par", headers=h)),
        ("GET /products", lambda: c.get("/products", headers=h)),
        ("POST chat message", lambda: c.post(f"/chat/conversations/{conv}/messages", headers=h, json={"content": "Quelles interactions entre mes médicaments ?"})),
        ("GET /scans", lambda: c.get("/scans", headers=h)),
    ]
    print(f"{'endpoint':44} {'p50 ms':>8} {'max ms':>8} {'SQL/req':>8} {'status':>6} {'bytes':>8}")
    for name, fn in cases:
        fn(); ts = []; qs = []
        for _ in range(15):
            n["q"] = 0; t = time.perf_counter(); r = fn(); ts.append((time.perf_counter() - t) * 1000); qs.append(n["q"])
        print(f"{name:44} {st.median(ts):8.1f} {max(ts):8.1f} {st.median(qs):8.0f} {r.status_code:>6} {len(r.content):8}")
