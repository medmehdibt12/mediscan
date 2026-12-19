import re
from datetime import date, timedelta


def times_per_day(freq):
    """'3 fois/jour' -> 3 ; 'matin et soir' -> 2 ; 'le matin' -> 1 ; illisible ('?') -> None."""
    if not freq:
        return None
    f = str(freq).lower()
    m = re.match(r"\s*(\d+)\s*fois", f)
    if m:
        return int(m.group(1))
    if "matin et soir" in f:
        return 2
    if f.strip() in ("le matin", "le soir"):
        return 1
    return None


def qty_from_dose(dose):
    """'2 comprimés' -> 2 ; '? comprimé' -> None."""
    m = re.match(r"\s*(\d+)", str(dose or ""))
    return int(m.group(1)) if m else None


def duration_days(duree):
    """'5 jours' -> 5 ; '2 semaines' -> 14 ; '1 mois' -> 30 ; illisible -> None."""
    m = re.match(r"\s*(\d+)\s*(jour|semaine|mois)", str(duree or "").lower())
    if not m:
        return None
    return int(m.group(1)) * {"jour": 1, "semaine": 7, "mois": 30}[m.group(2)]


def _to_min(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _fmt(minutes):
    minutes = int(round(minutes / 15) * 15)  # arrondi au quart d'heure
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def slot_times(freq, wake="08:00", bed="22:00"):
    """Horaires de prise répartis entre le réveil et 2 h avant le coucher (aucune prise la nuit)."""
    n = times_per_day(freq)
    if n is None or n < 1:
        return None
    first, last = _to_min(wake), _to_min(bed) - 120
    f = str(freq).lower().strip()
    if f == "le soir":
        return [_fmt(last)]
    if n == 1:
        return [_fmt(first)]
    step = (last - first) / (n - 1)
    return [_fmt(first + i * step) for i in range(n)]


def build_schedule(meds, start=None, wake="08:00", bed="22:00"):
    """meds : liste de dicts {nom, dose, frequence, duree} (après confirmation du patient).
    Renvoie (prises, non_planifies)."""
    start = start or date.today()
    prises, rest = [], []
    for m in meds:
        nom = m.get("nom") or m.get("nom_lu") or "?"
        times = slot_times(m.get("frequence"), wake, bed)
        days = duration_days(m.get("duree"))
        if times is None or days is None:
            rest.append({"medicament": nom, "raison": "fréquence ou durée illisible : à confirmer par le patient"})
            continue
        for d in range(days):
            for t in times:
                prises.append({
                    "date": (start + timedelta(days=d)).isoformat(),
                    "heure": t,
                    "medicament": nom,
                    "dose": m.get("dose") or "?",
                })
    prises.sort(key=lambda p: (p["date"], p["heure"], p["medicament"]))
    return prises, rest


def prises_du_jour(prises, jour=None):
    jour = (jour or date.today()).isoformat()
    return [p for p in prises if p["date"] == jour]