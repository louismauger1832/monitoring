"""Présence des appareils Tailscale (J9 lot C, choix 7 de Louis, « à simplifier dans l'onglet Tailscale ») : textes
de la carte d'un appareil, à partir du champ `presence` que le relais v0.8 ajoute à /v2/etat (contrat_api.md § v0.8).
Pur (sans Qt) : testé sans écran. Relais d'avant v0.8 (presence None) : mêmes textes qu'avant.
"""
from . import formats as F


def _depuis(iso, ref):
    return F.duree(F.secondes_depuis(iso, ref), court=False) if iso else None


def _connexions(n):
    if not n:
        return None
    return f"{n}\u00a0connexion{'s' if n > 1 else ''}\u00a0sur\u00a07\u00a0j"      # insécables : pas coupé en deux


def textes(a, ref=None):
    """(état, détail, bulle d'aide) d'un appareil normalisé (client.normaliser). détail = "" : ligne cachée."""
    en = a.get("en_ligne")
    p = a.get("presence")
    vu = a.get("vu") or (p or {}).get("vu_en_ligne")
    if en is None:
        return "État inconnu", "", ""
    if p is None:                                         # relais d'avant v0.8
        if en:
            return "En ligne", "", ""
        return "Hors ligne" + (f" · vu {F.il_y_a(vu, ref)}" if vu else ""), "", ""
    morceaux, aide = [], []
    d = _depuis(p.get("depuis"), ref)
    suivi = F.date_courte(p.get("suivi_depuis")) if p.get("suivi_depuis") else None
    if en:
        if d and not p.get("approx"):
            etat = f"En ligne depuis {d}"
            morceaux.append(f"connecté {F.date_courte(p['depuis'])}")
        else:
            etat = "En ligne"
            if d:
                morceaux.append(f"depuis au moins {d}")
                aide.append("Le relais ne suivait pas encore cet appareil (ou était arrêté) quand il s'est connecté.")
    else:
        etat = "Hors ligne" + (f" · vu {F.il_y_a(vu, ref)}" if vu else "")
        if vu:
            aide.append(f"Vu en ligne pour la dernière fois : {F.date_courte(vu)}.")
        elif d:
            morceaux.append(f"hors ligne depuis au moins {d}")
    c = _connexions(p.get("passages_7j"))
    if c:
        morceaux.append(c)
    if suivi:
        aide.append(f"Présence suivie par le relais depuis : {suivi} (historique de 30 jours).")
    return etat, " · ".join(morceaux), "\n".join(aide)
