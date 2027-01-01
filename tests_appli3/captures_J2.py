"""Captures de l'appli RÉELLE (Fenetre = cadre du lot B), hors écran, contre le relais d'essai v3 + faux relevé :
10 onglets × thèmes pâle / vif × 1366×768 et 1440×900, plus le bandeau « hors ligne » (relais coupé, chiffres
grisés) et le fondu d'un changement d'onglet à t = 30 ms (titre retapé, contenu 6 px plus bas).
Sortie : working/captures/app3_J2/.

    QT_QPA_PLATFORM=offscreen venv/bin/python tests_appli3/captures_J2.py
"""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring3_cap_")
sys.dont_write_bytecode = True
ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI)]

from PySide6.QtWidgets import QApplication  # noqa: E402

from app3.fenetre import Fenetre  # noqa: E402
from app3.ui import theme as theme_ui  # noqa: E402
from app3.onglets import ONGLETS  # noqa: E402
from banc import Banc  # noqa: E402

SORTIE = ICI.parent / "captures" / "app3_J2"
TAILLES = ((1366, 768), (1440, 900))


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


def main():
    SORTIE.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    banc = Banc(Path(tempfile.mkdtemp(prefix="banc3_cap_")))
    faites = []
    try:
        banc.lancer_vivant()
        banc.lancer_relais()
        for theme in ("pale", "vif"):
            theme_ui.appliquer(app, theme)
            for (l, h) in TAILLES:
                f = Fenetre({"relais": banc.url, "jeton": banc.jeton, "theme": theme})
                f.resize(l, h)
                f.show()
                f.demarrer_connexion()
                assert attendre(app, f.a_jour, 20), "pas de données du relais d'essai"
                tourner(app, 1.5)
                for o in ONGLETS:
                    f.aller(o.cle)
                    tourner(app, 0.6)          # animation de la barre (260 ms) finie
                    nom = SORTIE / f"{theme}_{l}x{h}_{ONGLETS.index(o) + 1:02d}_{o.cle}.png"
                    f.grab().save(str(nom))
                    faites.append(nom.name)
                f.aller("vue")
                tourner(app, 0.6)
                # fondu figé à t = 30 ms : Vue d'ensemble -> Processus
                f.aller("processus")
                f.barre.horloge.arreter()
                f.barre.horloge.poser(30)
                nom = SORTIE / f"{theme}_{l}x{h}_fondu_30ms.png"
                f.grab().save(str(nom))
                faites.append(nom.name)
                f.barre.horloge.poser(1e9)
                f.arreter_connexion()
                f.close()
        # bandeau hors ligne : relais coupé pendant que l'appli tourne
        for theme in ("pale", "vif"):
            theme_ui.appliquer(app, theme)
            if banc.p_relais is None:
                banc.lancer_relais()
            fenetres = []
            for (l, h) in TAILLES:
                f = Fenetre({"relais": banc.url, "jeton": banc.jeton, "theme": theme})
                f.resize(l, h)
                f.show()
                f.demarrer_connexion()
                fenetres.append((f, l, h))
            assert all(attendre(app, f.a_jour, 20) for f, _, _ in fenetres)
            tourner(app, 1.0)
            banc.arreter_relais()
            assert all(attendre(app, lambda f=f: f.etat.connexion == "hors_ligne", 40) for f, _, _ in fenetres)
            tourner(app, 1.2)
            for f, l, h in fenetres:
                nom = SORTIE / f"{theme}_{l}x{h}_hors_ligne.png"
                f.grab().save(str(nom))
                faites.append(nom.name)
                f.arreter_connexion()
                f.close()
    finally:
        banc.arreter()
    print(f"{len(faites)} captures dans {SORTIE}")


if __name__ == "__main__":
    main()
