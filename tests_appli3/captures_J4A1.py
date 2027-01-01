"""Captures de l'onglet Sites (J4 lot A1) dans l'appli RÉELLE (Fenetre), hors écran, contre le banc J4
(tests_appli3/banc_j4.py : arbre fusionné J4, gardiens d'essai, faux systemctl, jeton de TEST) : thèmes pâle / vif ×
1366×768 (compacte) et 1440×900, UNE fenêtre à la fois. États posés par de vrais ordres au banc avant les captures :
Orbit en pause 1 h (gel), site familial éteint durable ; 3 tâches programmées. Par fenêtre : Sites (fiche d'Orbit),
confirmation (« Annuler » à la place de « Éteindre », « Confirmer l'arrêt durable » dessous), Programmation, Logs
(site familial), Incidents. Sortie : working/captures/app3_J4A1/.

    QT_QPA_PLATFORM=offscreen venv/bin/python tests_appli3/captures_J4A1.py
"""
import json
import os
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring3_cap_")
sys.dont_write_bytecode = True
ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI)]

from PySide6.QtWidgets import QApplication  # noqa: E402

from app3.fenetre import Fenetre  # noqa: E402
from app3.ui import theme as theme_ui  # noqa: E402
from banc_j4 import BancJ4  # noqa: E402

# J6 lot C1 (30/12/2026) : 960×600 (fenêtre minimale) et 1093×614 (1366×768 à 125 %) en plus ; avant : app3_J4A1
SORTIE = ICI.parent / "captures" / os.environ.get("CAPTURES_SITES", "app3_J6C1")
TAILLES = ((960, 600), (1093, 614), (1366, 768), (1440, 900))


def tourner(app, s):
    fin = time.monotonic() + s
    while time.monotonic() < fin:
        app.processEvents()
        time.sleep(0.01)


def attendre(app, cond, s):
    fin = time.monotonic() + s
    while time.monotonic() < fin and not cond():
        app.processEvents()
        time.sleep(0.02)
    return cond()


def poster(banc, chemin, corps):
    with urllib.request.urlopen(banc.requete(chemin, corps), timeout=10) as r:
        return r.status


def main():
    SORTIE.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    banc = BancJ4(Path(tempfile.mkdtemp(prefix="bj4cap_")), duree_s=1200)
    faites = []
    try:
        banc.tout_lancer()
        poster(banc, "/v3/site/orbit/pause", {"duree_min": 60})
        poster(banc, "/v3/site/site/eteindre", {})
        for t in ({"cible": "orbit", "action": "pause", "quand": "regulier", "heure": "01:00", "jours": list(range(7)),
                   "duree_min": 360},
                  {"cible": "devis", "action": "eteindre", "quand": "une_fois", "heure": "23:30",
                   "date": "2026-12-31"},
                  {"cible": "site", "action": "allumer", "quand": "regulier", "heure": "07:15", "jours": [0, 1, 2, 3, 4]}):
            poster(banc, "/v3/programmation", t)
        fin = time.monotonic() + 30
        while time.monotonic() < fin:
            s = banc.statut()
            if (s["orbit"].get("pause") and s["famille"].get("durable")):
                break
            time.sleep(0.5)
        taches = banc.lire("/v3/programmation")["taches"]
        # 3e tâche suspendue (pour voir la ligne grisée)
        poster(banc, f"/v3/programmation/{taches[2]['id']}", {"actif": False})
        for theme in ("pale", "vif"):
            theme_ui.appliquer(app, theme)
            for (l, h) in TAILLES:
                f = Fenetre({"relais": banc.url, "jeton": banc.jeton, "theme": theme})
                f.resize(l, h)
                f.show()
                f.demarrer_connexion()
                attendre(app, f.a_jour, 20)
                base = f"{theme}_{l}x{h}"
                ps = f.pages["sites"]
                f.aller("sites", anime=False)
                attendre(app, lambda: ps.etats()["orbit"][1]["code"] == "pause", 15)
                ps.choisir("orbit")
                tourner(app, 1.0)
                f.grab().save(str(SORTIE / f"{base}_sites.png"))
                faites.append(f"{base}_sites.png")
                ps.choisir("devis")
                ps.clic_action("eteindre")          # 1er clic seulement : rien n'est envoyé
                tourner(app, .3)
                f.grab().save(str(SORTIE / f"{base}_sites_confirmer.png"))
                faites.append(f"{base}_sites_confirmer.png")
                ps.annuler_confirmation()
                ps.choisir("devis")
                ps.clic_action("pause")
                tourner(app, .3)
                f.grab().save(str(SORTIE / f"{base}_sites_confirmer_pause.png"))
                faites.append(f"{base}_sites_confirmer_pause.png")
                ps.annuler_confirmation()
                ps.sous.choisir("programmation")
                attendre(app, lambda: ps.prog["liste"] is not None, 10)
                ps.tableau_prog.choisir(taches[0]["id"])
                tourner(app, .5)
                f.grab().save(str(SORTIE / f"{base}_sites_programmation.png"))
                faites.append(f"{base}_sites_programmation.png")
                ps.sous.choisir("logs")
                ps.logs_site.choisir("site")
                attendre(app, lambda: ps.logs["donnees"] is not None and ps.logs["donnees"].get("site") == "famille",
                         10)
                tourner(app, .5)
                f.grab().save(str(SORTIE / f"{base}_sites_logs.png"))
                faites.append(f"{base}_sites_logs.png")
                ps.logs_site.choisir("devis")
                attendre(app, lambda: ps.logs["donnees"] is not None and ps.logs["donnees"].get("site") == "devis",
                         10)
                tourner(app, .5)
                f.grab().save(str(SORTIE / f"{base}_sites_logs_devis.png"))
                faites.append(f"{base}_sites_logs_devis.png")
                ps.sous.choisir("incidents")
                attendre(app, lambda: ps.inc["incidents"] is not None and ps.inc["historique"] is not None, 15)
                tourner(app, .5)
                f.grab().save(str(SORTIE / f"{base}_sites_incidents.png"))
                faites.append(f"{base}_sites_incidents.png")
                ps.sous.choisir("etat")
                f.close()
                tourner(app, .3)
    finally:
        banc.arreter()
    print(json.dumps({"captures": faites, "dossier": str(SORTIE)}, indent=1))


if __name__ == "__main__":
    main()
