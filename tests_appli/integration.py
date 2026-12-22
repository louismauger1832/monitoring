"""Intégration J1 (C9) et J2 : l'appli contre l'instance d'essai RÉELLE du relais (pas le faux relais).

    # 1. instance d'essai (jeton de test, jamais celui de production) :
    cd ~/Projet/tension_servs && RELAIS_JETON_ESSAI=<jeton de test> python3 relais.py --essai 127.0.0.1:8496
    # 2. captures des 5 pages, sombre 1280×800 et clair 1000×700 :
    cd ~/Projet/monitoring/working
    RELAIS_JETON_ESSAI=<même jeton> QT_QPA_PLATFORM=offscreen venv/bin/python tests_appli/integration.py
    # 3. arrêter l'instance par son port (8496).

Sans RELAIS_JETON_ESSAI : rien n'est fait (sortie 0, « sauté »). Adresse : RELAIS_ESSAI_URL (défaut
http://127.0.0.1:8496). Écrit captures/J2/integration/<theme>_<LxH>_<page>.png (ou le dossier INTEGRATION_SORTIE)
et integration.json (état lu par
l'appli, contrôles faits) ; sortie 1 si un contrôle échoue (bandeau hors ligne, pas de données…).
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ICI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICI))

os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring_integration_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

URL = os.environ.get("RELAIS_ESSAI_URL", "http://127.0.0.1:8496")
JETON = os.environ.get("RELAIS_JETON_ESSAI", "").strip()
# B8 : dossier de sortie choisi par INTEGRATION_SORTIE (défaut inchangé : captures/J2/integration)
SORTIE = Path(os.environ["INTEGRATION_SORTIE"]).expanduser() if os.environ.get("INTEGRATION_SORTIE") \
    else ICI / "captures" / "J2" / "integration"
PAGES = ["ensemble", "sites", "services", "tailscale", "serveur", "journaux", "batterie"]
# J2 : avec INTEGRATION_ACTION=1 (instance d'essai en RELAIS_ACTIONS_ESSAI=simulees SEULEMENT), un ordre
# « relancer tailscale-cloud » est envoyé et suivi jusqu'au résultat (dernieres_actions).
ACTION = os.environ.get("INTEGRATION_ACTION") == "1"
PASSES = [("sombre", (1280, 800)), ("clair", (1000, 700))]
# Correcteur J2 B1 : avec INTEGRATION_OFF=1 (banc, gardien orbit en --pastilles v1), « Off » orbit envoyé à chaque
# passe : capture de la page Sites (<theme>_<LxH>_off_orbit.png), contrôle gris « Éteint par Louis », puis « On ».
OFF = os.environ.get("INTEGRATION_OFF") == "1"


def main():
    if not JETON:
        print("sauté : RELAIS_JETON_ESSAI absent (instance d'essai non indiquée)")
        return 0
    from PySide6.QtWidgets import QApplication
    from app import config
    from app import client
    from app.pages import sites_en_ligne
    from app.fenetre import Fenetre, creer_application

    def attendre(cond, max_s):
        fin = time.time() + max_s
        while time.time() < fin:
            QApplication.processEvents()
            if cond():
                return True
            time.sleep(0.015)
        QApplication.processEvents()
        return cond()

    creer_application(["integration"])
    SORTIE.mkdir(parents=True, exist_ok=True)
    erreurs, controles, fichiers = [], [], []
    for th, taille in PASSES:
        f = Fenetre(dict(config.DEFAUTS, relais=URL, jeton=JETON, theme=th))
        f.resize(*taille)
        f.show()
        if not attendre(lambda: f.etat is not None or f.erreur is not None, 20) or f.etat is None:
            erreurs.append(f"{th} : pas de données ({f.erreur})")
            f.close()
            continue
        attendre(lambda: False, 1.4)
        e = f.etat
        n_sites = len(e["sites"])
        ok_sites = sites_en_ligne(e)[0]
        c = {
            "theme": th, "taille": f"{taille[0]}x{taille[1]}", "heure": e["heure"],
            "resume": e["resume"], "services": len(e["services"]),
            "tuile_sites": f.pages["ensemble"].t_sites.valeur.text(), "sites_ok_calcules": f"{ok_sites}/{n_sites}",
            "tuile_services": f.pages["ensemble"].t_services.valeur.text(),
            "tuile_tailscale": f.pages["ensemble"].t_tailscale.valeur.text(),
            "tailscale": [(a["nom"], a["role"], a["en_ligne"]) for a in e["tailscale"]["appareils"]],
            "bandeau_hors_ligne": f.bandeau.isVisible(), "direct": f.direct.texte.text(),
            "nav_serveur": f.nav.serveur.text(), "titre_fenetre": f.windowTitle(),
        }
        if f.bandeau.isVisible() or f.erreur is not None:
            erreurs.append(f"{th} : bandeau hors ligne visible ({f.erreur})")
        if c["tuile_sites"] != c["sites_ok_calcules"]:
            erreurs.append(f"{th} : tuile sites {c['tuile_sites']} au lieu de {c['sites_ok_calcules']}")
        if ACTION and th == PASSES[0][0]:
            s = f.gestion.envoyer("tailscale-cloud", "relancer", "tailscale-cloud")
            vus = []
            attendre(lambda: (vus.append(s.etape) if not vus or vus[-1] != s.etape else None,
                              s.etape in ("fini", "erreur"))[1], 40)
            c["action"] = {"etapes": vus, "ok": s.ok, "message": s.message, "id_action": s.id_action}
            if s.etape != "fini":
                erreurs.append(f"action : {s.etape} {s.message}")
        if OFF:
            from app.pages import TEXTE_ETAT_SITE, etat_du_site

            def ordre(sens):
                s = f.gestion.envoyer("orbit", sens, "Orbit")
                attendre(lambda: s.etape in ("fini", "erreur"), 60)
                return s
            s = ordre("off")
            attendre(lambda: False, 6)    # deux relectures de /v2/etat après le résultat
            o = next(x for x in f.etat["sites"] if x["id"] == "orbit")
            vu = etat_du_site(o, f.etat)
            f.aller("sites")
            attendre(lambda: False, 1.3)
            chemin = SORTIE / f"{th}_{taille[0]}x{taille[1]}_off_orbit.png"
            f.grab().save(str(chemin))
            fichiers.append(chemin.name)
            print("  ", chemin.name)
            c["off_orbit"] = {"ok": s.ok, "message": s.message, "pastille": o["pastille"], "etat_appli": vu,
                              "texte": TEXTE_ETAT_SITE.get(vu)}
            if not s.ok or vu != "eteint":
                erreurs.append(f"{th} : Off orbit → {vu} ({o['pastille']}, {s.message})")
            s = ordre("on")
            attendre(lambda: False, 6)
            c["on_orbit"] = {"ok": s.ok, "message": s.message,
                             "pastille": next(x for x in f.etat["sites"] if x["id"] == "orbit")["pastille"]}
        for page in PAGES:
            f.aller(page)
            attendre(lambda: False, 1.3)
            if page in ("journaux", "batterie"):
                pg = f.pages[page]
                attendre(lambda: (pg.donnees if page == "journaux" else pg.d) is not None, 10)
                attendre(lambda: False, 0.8)
            chemin = SORTIE / f"{th}_{taille[0]}x{taille[1]}_{page}.png"
            f.grab().save(str(chemin))
            fichiers.append(chemin.name)
            print("  ", chemin.name)
        controles.append(c)
        f.minuteur.stop()
        f.close()
    (SORTIE / "integration.json").write_text(json.dumps(
        {"relais": URL, "controles": controles, "captures": fichiers, "erreurs": erreurs},
        ensure_ascii=False, indent=1), encoding="utf-8")
    for c in controles:
        print(f"{c['theme']} {c['taille']} : sites {c['tuile_sites']}, services {c['tuile_services']} "
              f"({c['services']}), Tailscale {c['tuile_tailscale']}, bandeau {c['bandeau_hors_ligne']}, "
              f"{c['direct']}, résumé {c['resume']['niveau']}")
    for x in erreurs:
        print("ERREUR", x)
    print(len(fichiers), "captures dans", SORTIE)
    return 1 if erreurs or len(fichiers) != (len(PAGES) + OFF) * len(PASSES) else 0


if __name__ == "__main__":
    sys.exit(main())
