"""Mise en forme française des valeurs (sans Qt). Toute valeur None s'affiche « — »."""
from datetime import datetime

TIRET = "—"


def iso(x):
    try:
        return datetime.fromisoformat(x) if x else None
    except (TypeError, ValueError):
        return None


def secondes_depuis(x, maintenant=None):
    d = iso(x)
    if d is None:
        return None
    return max(0, ((maintenant or datetime.now()) - d).total_seconds())


def duree(s, court=False):
    """612000 -> « 7 j 2 h » ; 3700 -> « 1 h 1 min » ; 42 -> « 42 s »."""
    if s is None:
        return TIRET
    s = int(s)
    j, r = divmod(s, 86400)
    h, r = divmod(r, 3600)
    m, sec = divmod(r, 60)
    if j:
        return f"{j} j" if court or not h else f"{j} j {h} h"
    if h:
        return f"{h} h" if court or not m else f"{h} h {m:02d}"
    if m:
        return f"{m} min"
    return f"{sec} s"


def il_y_a(x, maintenant=None):
    s = secondes_depuis(x, maintenant)
    if s is None:
        return TIRET
    if s < 5:
        return "à l'instant"
    return "il y a " + duree(s, court=True)


def heure(x):
    d = iso(x)
    return d.strftime("%H:%M:%S") if d else TIRET


def date_courte(x):
    d = iso(x)
    if d is None:
        return TIRET
    aujourd_hui = datetime.now().date()
    if d.date() == aujourd_hui:
        return "aujourd'hui " + d.strftime("%H:%M")
    if (aujourd_hui - d.date()).days == 1:
        return "hier " + d.strftime("%H:%M")
    return d.strftime("%d/%m %H:%M")


def nombre(x, decimales=0):
    if x is None:
        return TIRET
    t = f"{x:,.{decimales}f}".replace(",", " ").replace(".", ",")
    return t


def taille(o):
    if o is None:
        return TIRET
    for unite, f in (("Go", 1024 ** 3), ("Mo", 1024 ** 2), ("ko", 1024)):
        if o >= f:
            return f"{nombre(o / f, 1)} {unite}"
    return f"{int(o)} o"


def pourcent(u, t):
    if u is None or not t:
        return None
    return max(0.0, min(1.0, u / t))
