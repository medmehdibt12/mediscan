import re
from datetime import date, timedelta


def interval_hours(freq):
    """'toutes les 8 h' -> 8 ; None si ce n'est pas un rythme en heures, ou s'il ne divise pas 24 (« toutes les 42 h » : mauvaise lecture)."""
    m = re.match(r"\s*toutes\s+les\s+(\d+)\s*h", str(freq or "").lower())
    h = int(m.group(1)) if m else 0
    return h if h in (4, 6, 8, 12, 24) else None


def times_per_day(freq):
    """'3 fois/jour' -> 3 ; 'matin et soir' -> 2 ; 'le matin' -> 1 ; illisible ('?') -> None."""
    if not freq:
        return None
    f = str(freq).lower()
    m = re.match(r"\s*(\d+)\s*fois", f)
    if m:
        return int(m.group(1))
    if interval_hours(f):
        return 24 // interval_hours(f)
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
    h = interval_hours(freq)
    if h:                       # l'écart prescrit est respecté, même la nuit : ce n'est pas à MediScan de le modifier
        return [_fmt((first + i * h * 60) % 1440) for i in range(24 // h)]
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
            si_besoin = re.match(r"\s*si\b", str(m.get("frequence") or "").lower())
            rest.append({"medicament": nom, "raison": "à prendre seulement si besoin : pas d'horaire fixe" if si_besoin
                         else "fréquence ou durée illisible : à confirmer par le patient"})
            continue
        for d in range(days):
            for t in times:
                # rythme en heures : une prise après minuit appartient au lendemain (08:00, 16:00 puis 00:00 le jour suivant)
                lendemain = interval_hours(m.get("frequence")) and _to_min(t) < _to_min(times[0])
                prises.append({
                    "date": (start + timedelta(days=d + bool(lendemain))).isoformat(),
                    "heure": t,
                    "medicament": nom,
                    "dose": m.get("dose") or "?",
                })
    prises.sort(key=lambda p: (p["date"], p["heure"], p["medicament"]))
    return prises, rest


def prises_du_jour(prises, jour=None):
    jour = (jour or date.today()).isoformat()
    return [p for p in prises if p["date"] == jour]