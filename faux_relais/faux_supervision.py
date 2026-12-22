"""v0.9 (J10 lot F) : réponse FACTICE de GET /v2/supervision pour le faux relais (mêmes champs que
tension_servs/monitoring_supervision.py). Aucune donnée réelle.
Modes (POST /_supervision/<mode>) : « normal » (défaut : 5 gardiens normaux), « relance » (orbit-gardien relancé
automatiquement il y a 3 min, figé depuis 12 min ; devis-gardien laissé tel quel : site éteint par Louis),
« suspendu » (famille-gardien : 3 échecs dans l'heure), « ancien » (404 : relais d'avant le lot F)."""
from datetime import datetime, timedelta

MODE = {"m": "normal"}
GARDIENS = [("devis-ordres", "Ordres du devis", "devis", False), ("orbit-gardien", "Gardien d'Orbit", "orbit", True),
            ("famille-gardien", "Gardien du site familial", "site", True),
            ("cloud-gardien", "Gardien du cloud", "cloud", True), ("devis-gardien", "Gardien du devis", "devis", False)]


def changer(nom):
    if nom in ("normal", "relance", "suspendu", "ancien"):
        MODE["m"] = nom
        return True
    return False


def _iso(d):
    return d.isoformat(timespec="seconds")


def reponse():
    """(code, corps)."""
    if MODE["m"] == "ancien":
        return 404, {"erreur": "Route inconnue"}
    m = datetime.now().replace(microsecond=0)
    gardiens = []
    for u, nom, site, bat in GARDIENS:
        g = {"unite": u, "nom": nom, "site": site, "etat": "ok", "systemd": "active", "sous_etat": "running",
             "enabled": True, "actif_depuis_s": 104000, "suspect": 0, "suspendu": False, "alerte": None,
             "relances_heure": 0, "echecs_heure": 0, "prochaine_possible": None, "relances": [],
             "battement": {"disponible": bat, "dernier": _iso(m - timedelta(seconds=23)) if bat else None,
                           "age_s": 23 if bat else None, "periode_s": 60 if bat else None,
                           "seuil_s": 300 if bat else None},
             "detail": "actif ; battement il y a 23 s" if bat else
             "actif (ce gardien n'écrit pas de battement : état systemd seulement)"}
        if MODE["m"] == "relance" and u == "orbit-gardien":
            g.update(relances_heure=1, prochaine_possible=_iso(m + timedelta(minutes=12)),
                     detail="orbit-gardien figé depuis 12 min : relancé par le relais, actif",
                     relances=[{"id_action": "a-20261204-153000-orbit-gardien", "quand": _iso(m - timedelta(minutes=3)),
                                "raison": "orbit-gardien figé depuis 12 min", "ok": True,
                                "message": "orbit-gardien figé depuis 12 min : relancé par le relais, actif"}])
            g["battement"].update(dernier=_iso(m - timedelta(seconds=41)), age_s=41)
        if MODE["m"] == "relance" and u == "devis-gardien":
            g.update(etat="ignore", systemd="inactive", sous_etat="dead",
                     detail="devis-gardien arrêté (inactive) ; pas de relance : site éteint par Louis (pastille grise)")
        if MODE["m"] == "suspendu" and u == "famille-gardien":
            g.update(etat="suspendu", systemd="failed", sous_etat="failed", suspendu=True, relances_heure=3,
                     echecs_heure=3, alerte="famille-gardien : relances automatiques suspendues après 3 échecs dans "
                                            "l'heure ; à voir à la main",
                     detail="famille-gardien arrêté (failed) ; relances automatiques suspendues (3 échecs dans "
                            "l'heure) jusqu'au retour à la normale",
                     relances=[{"id_action": f"a-20261204-15{30 - 15 * i:02d}00-famille-gardien",
                                "quand": _iso(m - timedelta(minutes=5 + 15 * i)),
                                "raison": "famille-gardien arrêté (failed)", "ok": False,
                                "message": "famille-gardien arrêté (failed) : relancé, mais pas actif après 5 s "
                                           "(failed)"} for i in range(3)])
        gardiens.append(g)
    rel = sum(len(g["relances"]) for g in gardiens)
    return 200, {"active": True, "mode": "supervision", "raison": "", "heure": _iso(m),
                 "dernier_releve": _iso(m - timedelta(seconds=17)), "periode_s": 60,
                 "regles": {"releves_pour_confirmer": 2, "seuil_fige_n": 5, "entre_relances_min": 15,
                            "max_par_heure": 3, "echecs_avant_suspension": 3},
                 "relances_24h": rel, "gardiens": gardiens}
