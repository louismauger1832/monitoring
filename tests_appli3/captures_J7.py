"""Captures de J7 (Réglages › Mise à jour et Retour à la 2.0) dans l'appli RÉELLE (Fenetre), hors écran, contre le
relais d'essai du banc (tests_appli3/banc.py ; jeton de TEST). Thèmes pâle / vif × 960×600 et 1366×768 ; états :
démarrage avec Windows (haut de page), version disponible, retour armé, échec de téléchargement, à jour sans
2.0 gardée. Sortie : working/captures/app3_J7/.
Tout est arrêté à la fin (PID exacts, par le banc).

    QT_QPA_PLATFORM=offscreen venv/bin/python tests_appli3/captures_J7.py
"""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring3_capJ7_")
sys.dont_write_bytecode = True
ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI)]

from PySide6.QtWidgets import QApplication  # noqa: E402

from app3 import mise_a_jour as M, retour  # noqa: E402
from app3.fenetre import Fenetre  # noqa: E402
from app3.ui import theme as theme_ui  # noqa: E402
from banc import Banc  # noqa: E402

SORTIE = ICI.parent / "captures" / "app3_J7"
TAILLES = ((960, 600), (1366, 768))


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


def gardee(dossier):
    d = dossier / "anciennes" / "Monitoring_20261231_101500"
    d.mkdir(parents=True, exist_ok=True)
    (d / "Monitoring.exe").write_bytes(b"MZ")
    (d / "version.txt").write_text("2.0\n", encoding="utf-8")
    inst = dossier / "Programs" / "Monitoring"
    inst.mkdir(parents=True, exist_ok=True)
    (inst / "MiseAJour.exe").write_bytes(b"MZ")
    return dossier / "anciennes", inst


def main():
    """Une fenêtre par processus : dans un même processus, la 2e Fenetre reçoit des boutons à police de la feuille de
    style (taille en points, plus large) et leurs textes sont coupés à la capture (artefact des captures, vu le
    31/12/2026 : l'appli n'ouvre qu'une fenêtre)."""
    if len(sys.argv) == 3:
        return capturer(sys.argv[1], tuple(int(x) for x in sys.argv[2].split("x")))
    import subprocess
    for theme in ("pale", "vif"):
        for (l, h) in TAILLES:
            subprocess.run(["timeout", "300", sys.executable, "-B", __file__, theme, f"{l}x{h}"], check=True)


def capturer(theme_seul, taille_seule):
    SORTIE.mkdir(parents=True, exist_ok=True)
    dossier = Path(tempfile.mkdtemp(prefix="capJ7_"))
    anciennes, inst = gardee(dossier)
    banc = Banc(dossier / "banc", duree_vivant=900)
    faites = []
    try:
        banc.lancer_vivant()
        banc.lancer_relais()
        app = QApplication.instance() or QApplication([])
        info = {"version": "3.1", "date": "2027-01-04", "url": "u", "taille": 1, "sha256": "0" * 64,
                "nouveautes": ["Monitoring 3.1 : finale de la 3.0", "Corrections de la bêta", "Graphique plus rapide"]}
        for theme in (theme_seul,):
            theme_ui.appliquer(app, theme)
            for (l, h) in (taille_seule,):
                f = Fenetre({"relais": banc.url, "jeton": banc.jeton, "theme": theme})
                f.resize(l, h)
                f.show()
                f.demarrer_connexion()
                attendre(app, f.a_jour, 20)
                m = f.maj
                m.active, m.anciennes, m.installee = True, str(anciennes), str(inst)
                m.ancienne = retour.trouver(m.anciennes, 2)
                m.info, m.lu_a, m.essai_a = info, time.time(), time.time()
                f.aller("reglages")
                p = f.pages["reglages"]
                tourner(app, .5)
                base = f"{theme}_{l}x{h}"

                def capt(nom):
                    m.change.emit()
                    p.filtrer({"vue": "maj"})
                    tourner(app, .5)
                    chemin = SORTIE / f"{base}_{nom}.png"
                    f.grab().save(str(chemin))
                    faites.append(str(chemin))

                class Registre:                      # faux registre : la clé posée par la 2.0
                    valeur = '"C:\\Users\\x\\AppData\\Local\\Programs\\Monitoring\\Monitoring.exe" --cache'

                    def lire(self):
                        return self.valeur

                    def ecrire(self, v):
                        self.valeur = v
                p.registre = Registre()
                p._montrer_demarrage()
                p.defile.verticalScrollBar().setValue(0)
                tourner(app, .5)
                chemin = SORTIE / f"{base}_0_demarrage_haut.png"
                f.grab().save(str(chemin))
                faites.append(str(chemin))
                capt("1_disponible")
                p.carte_retour._armer()
                capt("2_retour_arme")
                p.carte_retour.desarmer()
                m.phase, m.action = M.ECHEC, "installer"
                m.raison = "Fichier téléchargé incomplet ou modifié : rien n'est installé, réessaie"
                capt("3_echec")
                m.phase, m.raison = M.REPOS, ""
                m.info = dict(info, version="3.0", nouveautes=[])
                m.anciennes = str(dossier / "vide")
                m.ancienne = None
                capt("4_a_jour_sans_2_0")
                f.close()
                f.deleteLater()
                tourner(app, .3)
    finally:
        banc.arreter()
    print("\n".join(faites))


if __name__ == "__main__":
    main()
