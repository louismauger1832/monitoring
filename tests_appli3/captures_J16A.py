"""Captures du lot A de J16 (carte Charge de l'onglet Batterie, seuils dans Réglages, pastille de la Vue) dans
l'appli RÉELLE (Fenetre), hors écran, contre le relais d'essai J16 + le vrai service de charge + le faux Shelly
(tests_appli3/banc_charge.py ; jeton de TEST ; jamais la vraie prise).
Thèmes pâle / vif × 960×700, 1366×768, 1440×900. Sortie : working/captures/app3_J16A/. Tout est arrêté à la fin.

    QT_QPA_PLATFORM=offscreen venv/bin/python tests_appli3/captures_J16A.py [--vite]
"""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring3_cap16a_")
sys.dont_write_bytecode = True
ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI)]

from PySide6.QtWidgets import QApplication  # noqa: E402

from app3.fenetre import Fenetre  # noqa: E402
from app3.ui import theme as theme_ui  # noqa: E402
from banc_charge import BancCharge  # noqa: E402

SORTIE = ICI.parent / "captures" / "app3_J16A"
TAILLES = ((960, 700), (1366, 768), (1440, 900))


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
    vite = "--vite" in sys.argv
    SORTIE.mkdir(parents=True, exist_ok=True)
    dossier = Path(tempfile.mkdtemp(prefix="cap16a_"))
    banc = BancCharge(dossier / "banc", lecture=1, toggle=900, renouvellement=300, duree_s=900)
    faites = []
    try:
        banc.lancer(service=False)
        banc.faux("regler?output=1")
        banc.niveau(62, "Charging")
        banc.lancer_service()
        app = QApplication.instance() or QApplication([])
        for theme in (("pale",) if vite else ("pale", "vif")):
            theme_ui.appliquer(app, theme)
            for (l, h) in (TAILLES[1:2] if vite else TAILLES):
                banc.ecrire_intention("auto")
                banc.faux("reseau?etat=ok")
                banc.niveau(62, "Charging")
                banc.faux("regler?output=1")
                attendre(QApplication.instance() or QApplication([]),
                         lambda: banc.get()["prise"].get("allumee") is True, 10)
                f = Fenetre({"relais": banc.url, "jeton": banc.jeton, "theme": theme})
                f.resize(l, h)
                f.show()
                f.demarrer_connexion()
                attendre(app, f.a_jour, 20)
                pb = f.pages["batterie"]
                s = pb.suivi_charge
                carte = pb.apercu.carte_charge
                base = f"{theme}_{l}x{h}"

                def capt(nom, w=None):
                    tourner(app, .4)
                    chemin = SORTIE / f"{base}_{nom}.png"
                    (w or f).grab().save(str(chemin))
                    faites.append(str(chemin))

                def relire():
                    n = s.nb_lectures
                    s.lire()
                    attendre(app, lambda: s.nb_lectures > n and not f.acces.en_vol("charge_lire"), 10)
                    tourner(app, .2)

                f.aller("batterie", anime=False)
                attendre(app, lambda: s.donnees is not None, 15)
                capt("batterie_allumee")
                carte.clic("couper")                                  # confirmation ouverte
                capt("batterie_confirmation")
                carte.clic_confirmer()
                attendre(app, lambda: banc.sortie() is False, 10)
                relire()
                capt("batterie_coupee_minuterie")
                carte.clic("auto")
                attendre(app, lambda: not s.occupe(), 10)
                banc.faux("reseau?etat=coupe")                        # Wi-Fi de la prise coupé
                attendre(app, lambda: (banc.get()["prise"] or {}).get("joignable") is False, 15)
                relire()
                capt("batterie_injoignable")
                banc.faux("reseau?etat=ok")
                f.aller("reglages", anime=False)
                attendre(app, lambda: f.pages["reglages"].seuils.suivi is not None, 5)
                rg = f.pages["reglages"].seuils
                attendre(app, lambda: rg.bas.text() != "", 10)
                rg.bas.setText("3")
                rg._edite()
                rg.appliquer()
                attendre(app, lambda: not s.occupe(), 10)
                capt("reglages_seuils_refuses")
                rg.bas.setText("20")
                rg.haut.setText("90")
                rg._edite()
                rg.appliquer()
                attendre(app, lambda: not s.occupe(), 10)
                relire()
                capt("reglages_seuils_appliques")
                f.aller("vue", anime=False)
                relire()
                capt("vue_pastille_charge")
                if l == 960:                                          # la page Batterie seule à 904 px
                    f.aller("batterie", anime=False)
                    tourner(app, .3)
                    pb.resize(904, pb.height())
                    capt("page904_batterie", pb)
                f.arreter_connexion()
                f.acces.arreter()
                s.arreter()
                f.close()
                f.deleteLater()
                tourner(app, .3)
    finally:
        banc.arreter()
    print("\n".join(faites))


if __name__ == "__main__":
    main()
