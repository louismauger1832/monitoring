"""Captures du J3 lot V : Vue d'ensemble et Batterie (Aperçu, Statistiques), pâle / vif, 1366×768 (compacte) et
1440×900, UNE fenêtre à la fois, dont la souris sur une courbe (infobulle accrochée), le 1er clic sur « Arrêter » du
top 5 (« Annuler » sous le curseur ; « Confirmer » à gauche, ou la raison du refus) et l'en-tête à mi-fondu (sous-titre
entier) ; appli RÉELLE contre le banc du lot V (banc_v.py).
Sortie : working/captures/app3_J3V/.

    QT_QPA_PLATFORM=offscreen venv/bin/python -B tests_appli3/captures_J3V.py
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
from banc_v import BancV  # noqa: E402

SORTIE = ICI.parent / "captures" / "app3_J3V"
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
    banc = BancV(Path(tempfile.mkdtemp(prefix="banc3v_cap_")))
    faites = []

    def sauver(f, nom):
        chemin = SORTIE / nom
        f.grab().save(str(chemin))
        faites.append(chemin.name)

    try:
        banc.lancer()
        for theme in ("pale", "vif"):
            theme_ui.appliquer(app, theme)
            for (l, h) in TAILLES:
                base = f"{theme}_{l}x{h}"
                f = Fenetre({"relais": banc.url, "jeton": banc.jeton, "theme": theme})
                f.resize(l, h)
                f.show()
                f.demarrer_connexion()
                assert attendre(app, f.a_jour, 20), "pas de données du relais d'essai"
                vue = f.pages["vue"]
                assert attendre(app, lambda: vue.nb_courbes > 0, 20), "courbe 12 h non reçue"
                tourner(app, 2.5)
                sauver(f, f"{base}_1_vue.png")
                g = vue.courbe
                g.survoler(g.width() * 0.62)
                tourner(app, 0.3)
                sauver(f, f"{base}_2_vue_survol_courbe.png")
                g.quitter()
                if l == 1366:                       # 1er clic sur « Arrêter » du top 5 (rien n'est envoyé)
                    gm = vue.gourmands
                    i = next((k for k, b in enumerate(gm.boutons) if b.isVisible() and b.isEnabled()), None)
                    if i is not None:
                        gm.boutons[i].click()
                        attendre(app, lambda: gm.cible is not None and gm.cible["etape"] != "verif", 10)
                        tourner(app, 0.3)
                        sauver(f, f"{base}_8_vue_arreter_1er_clic.png")
                        gm.boutons[i].click()       # « Annuler »
                f.aller("batterie")
                f.barre.horloge.arreter()
                f.barre.horloge.poser(theme_ui.ANIM["duree"] * 0.25)      # en-tête à mi-fondu (le texte remonte)
                app.processEvents()
                f.entete.grab().save(str(SORTIE / f"{base}_9_entete_mi_fondu.png"))
                faites.append(f"{base}_9_entete_mi_fondu.png")
                f.barre.horloge.poser(10 ** 9)
                ap = f.pages["batterie"].apercu
                assert attendre(app, lambda: ap.nb_courbes > 0, 20), "courbes batterie non reçues"
                tourner(app, 0.8)
                sauver(f, f"{base}_3_batterie.png")
                ap.g_bat.survoler(ap.g_bat.width() * 0.55)
                tourner(app, 0.3)
                sauver(f, f"{base}_4_batterie_survol.png")
                ap.g_bat.quitter()
                ap.choisir_periode("7 j")
                assert attendre(app, lambda: ap.nb_courbes > 1, 20)
                tourner(app, 0.5)
                ap.g_w.survoler(ap.g_w.width() * 0.4)
                tourner(app, 0.3)
                sauver(f, f"{base}_5_batterie_7j_survol_watts.png")
                ap.g_w.quitter()
                pb = f.pages["batterie"]
                pb.montrer("stats")
                assert attendre(app, lambda: pb.stats.resultat is not None, 20), "statistiques non reçues"
                tourner(app, 0.6)
                sauver(f, f"{base}_6_statistiques.png")
                pb.stats.g_jours.survoler(pb.stats.g_jours.width() * 0.7)
                tourner(app, 0.3)
                sauver(f, f"{base}_7_statistiques_survol.png")
                pb.stats.g_jours.quitter()
                f.arreter_connexion()
                f.close()
                f.deleteLater()                     # une seule fenêtre à la fois
                tourner(app, 0.2)
    finally:
        banc.arreter()
    print(f"{len(faites)} captures dans {SORTIE}")


if __name__ == "__main__":
    main()
