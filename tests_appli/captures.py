"""Captures PNG de l'appli contre le faux relais (rendu hors écran).

    cd ~/Projet/monitoring/working
    QT_QPA_PLATFORM=offscreen venv/bin/python tests_appli/captures.py [--vite]

Écrit dans captures/J1/ : <theme>_<LxH>_<page>.png pour les 7 pages, sombre et clair, 1280×800 et 1000×700,
plus les cas particuliers (premier lancement, jeton refusé, relais muet sans données et avec données, panne,
attention, champs null) et des planches de contrôle (planche_*.png).
Polices : sous Linux, Segoe UI n'existe pas ; Qt prend DejaVu Sans (repli de theme.POLICES), plus large que Segoe
UI : si la mise en page tient ici, elle tient sous Windows. (Noto Sans de Nextcloud écartée : interligne de 2,4.)
"""
import json
import os
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ICI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICI))
sys.path.insert(0, str(ICI / "faux_relais"))

DOSSIER_CONF = tempfile.mkdtemp(prefix="monitoring_conf_")
os.environ["MONITORING_DOSSIER"] = DOSSIER_CONF
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QFontDatabase, QImage, QPainter, QColor  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import faux_relais  # noqa: E402
from app import config, theme  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402

PORT = int(os.environ.get("MONITORING_PORT_FAUX", "8497"))
SORTIE = ICI / "captures" / "J1"
PAGES = ["ensemble", "sites", "services", "tailscale", "serveur", "batterie", "cloud"]
TAILLES = [(1280, 800), (1000, 700)]


def attendre(cond, max_s=10.0):
    fin = time.time() + max_s
    while time.time() < fin:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.015)
    QApplication.processEvents()
    return cond()


def pause(s):
    attendre(lambda: False, s)


def variante(nom):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/_variante/{nom}", method="POST", data=b"")
    urllib.request.urlopen(req, timeout=3).read()


def conf(theme_nom, jeton="jeton-de-test"):
    c = dict(config.DEFAUTS, relais=f"http://127.0.0.1:{PORT}", jeton=jeton, theme=theme_nom)
    config.ecrire(c)
    return c


def fenetre(theme_nom, taille, jeton="jeton-de-test", vide=False):
    c = conf(theme_nom, jeton) if not vide else dict(config.DEFAUTS, relais="", jeton="", theme=theme_nom)
    f = Fenetre(c)
    f.resize(*taille)
    f.show()
    return f


def sauver(f, nom):
    SORTIE.mkdir(parents=True, exist_ok=True)
    chemin = SORTIE / f"{nom}.png"
    f.grab().save(str(chemin))
    print("  ", chemin.name)
    return chemin


def planche(chemins, nom, colonnes=2, echelle=0.5):
    imgs = [QImage(str(c)) for c in chemins]
    if not imgs:
        return
    w = max(i.width() for i in imgs) * echelle
    h = max(i.height() for i in imgs) * echelle
    lignes = (len(imgs) + colonnes - 1) // colonnes
    out = QImage(int(w * colonnes + 10 * (colonnes + 1)), int(h * lignes + 10 * (lignes + 1)), QImage.Format.Format_RGB32)
    out.fill(QColor("#222"))
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    for k, im in enumerate(imgs):
        x = 10 + (k % colonnes) * (w + 10)
        y = 10 + (k // colonnes) * (h + 10)
        p.drawImage(QPoint(int(x), int(y)), im.scaled(int(im.width() * echelle), int(im.height() * echelle),
                                                         Qt.AspectRatioMode.KeepAspectRatio,
                                                         Qt.TransformationMode.SmoothTransformation))
    p.end()
    out.save(str(SORTIE / f"{nom}.png"))
    print("  ", f"{nom}.png")


def main():
    vite = "--vite" in sys.argv
    app = creer_application(["captures"])
    serveur = faux_relais.demarrer(PORT, "ok")
    try:
        tailles = TAILLES[:1] if vite else TAILLES
        for th in ("sombre", "clair"):
            for taille in tailles:
                variante("ok")
                f = fenetre(th, taille)
                assert attendre(lambda: f.etat is not None, 10), "pas de données du faux relais"
                pause(1.4)
                faites = []
                for page in PAGES:
                    f.aller(page)
                    pause(1.3)
                    faites.append(sauver(f, f"{th}_{taille[0]}x{taille[1]}_{page}"))
                planche(faites, f"planche_{th}_{taille[0]}x{taille[1]}")
                f.close()
                f.deleteLater()
        if not vite:
            # variantes d'état (sombre et clair, 1280×800)
            for th in ("sombre", "clair"):
                for v in ("panne", "attention"):
                    variante(v)
                    f = fenetre(th, (1280, 800))
                    attendre(lambda: f.etat is not None, 10)
                    pause(1.4)
                    faites = []
                    for page in ("ensemble", "sites", "services", "serveur"):
                        f.aller(page)
                        pause(1.3)
                        faites.append(sauver(f, f"{th}_1280x800_{v}_{page}"))
                    planche(faites, f"planche_{th}_{v}")
                    f.close()
            # champs null
            variante("nulls")
            f = fenetre("sombre", (1280, 800))
            attendre(lambda: f.etat is not None, 10)
            pause(1.4)
            faites = []
            for page in ("ensemble", "sites", "services", "tailscale", "serveur", "batterie"):
                f.aller(page)
                pause(1.3)
                faites.append(sauver(f, f"sombre_1280x800_nulls_{page}"))
            planche(faites, "planche_nulls")
            f.close()
            # relais muet, avec des données déjà affichées (bandeau) : ok puis muet
            for th in ("sombre", "clair"):
                variante("ok")
                f = fenetre(th, (1280, 800))
                attendre(lambda: f.etat is not None, 10)
                pause(1.0)
                variante("muet")
                f.sonder()
                attendre(lambda: f.erreur is not None, 12)
                pause(1.0)
                sauver(f, f"{th}_1280x800_muet_avec_donnees")
                f.close()
            # relais muet dès le départ (aucune donnée) : écran « Relais injoignable » après le délai de 8 s
            for th in ("sombre", "clair"):
                variante("muet")
                f = fenetre(th, (1280, 800))
                pause(0.8)
                sauver(f, f"{th}_1280x800_connexion")
                attendre(lambda: f.erreur is not None, 12)
                pause(1.2)
                sauver(f, f"{th}_1280x800_muet_sans_donnees")
                f.close()
            variante("ok")
            # premier lancement, et jeton refusé
            for th in ("sombre", "clair"):
                f = fenetre(th, (1280, 800), vide=True)
                pause(1.0)
                sauver(f, f"{th}_1280x800_premier_lancement")
                f.premier.relais.setText(f"http://127.0.0.1:{PORT}")
                f.premier.jeton.setText("mauvais-jeton")
                f.premier.tester()
                attendre(lambda: f.premier.erreur.isVisible(), 5)
                pause(1.0)
                sauver(f, f"{th}_1280x800_premier_jeton_refuse")
                f.close()
            f = fenetre("sombre", (1000, 700), vide=True)
            pause(1.0)
            sauver(f, "sombre_1000x700_premier_lancement")
            f.close()
    finally:
        serveur.shutdown()
        serveur.server_close()
    print("Captures dans", SORTIE)


if __name__ == "__main__":
    main()
