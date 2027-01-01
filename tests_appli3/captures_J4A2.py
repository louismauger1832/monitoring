"""Captures des onglets Tailscale et Système (J4 lot A2) dans l'appli RÉELLE (Fenetre), hors écran, contre un relais
d'essai lancé sur l'arbre fusionné J4 (fusionner.sh) avec le banc banc_J14_lotS2.py : jeton de TEST, faux jeton du
devis, fausse tailnet, fausses versions GitHub, faux latence.json. Coffre : faux keyring en mémoire (valeurs factices).
Thèmes pâle / vif × 1366×768 (compacte) et 1440×900, une fenêtre à la fois. Sortie : working/captures/app3_J4A2/.

    A2_URL=http://127.0.0.1:8486 A2_JETON=<fichier du jeton de TEST> \
      QT_QPA_PLATFORM=offscreen venv/bin/python tests_appli3/captures_J4A2.py
"""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring3_cap_")
os.environ["MONITORING_COFFRE_ESSAI"] = "memoire"     # jamais le Gestionnaire d'identification réel
sys.dont_write_bytecode = True
ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI)]

from PySide6.QtWidgets import QApplication  # noqa: E402

from app3 import page_systeme as PS  # noqa: E402
from app3.fenetre import Fenetre  # noqa: E402
from app3.ui import theme as theme_ui  # noqa: E402

SORTIE = ICI.parent / "captures" / "app3_J4A2"
TAILLES = ((960, 600), (1366, 768), (1440, 900))


class FauxKeyring(object):
    """Keyring factice en mémoire (jamais le Gestionnaire d'identification réel)."""

    def __init__(self):
        self.d = {}

    def get_password(self, service, nom):
        return self.d.get((service, nom))

    def set_password(self, service, nom, v):
        self.d[(service, nom)] = v

    def delete_password(self, service, nom):
        self.d.pop((service, nom), None)


def faux_coffre():
    ecrit = {}
    c = PS.Coffre(kr=FauxKeyring(), lire_brut=lambda: dict(ecrit), ecrire=lambda **k: ecrit.update(k))
    for e in c.entrees()[:3]:
        c.definir_valeur(e["id"], "valeur-FACTICE-" + e["id"])
    return c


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
    url = os.environ["A2_URL"]
    jeton = Path(os.environ["A2_JETON"]).read_text(encoding="utf-8").strip()
    SORTIE.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    faites = []
    for theme in ("pale", "vif"):
        theme_ui.appliquer(app, theme)
        for (l, h) in TAILLES:
            f = Fenetre({"relais": url, "jeton": jeton, "theme": theme})
            ps = f.pages["systeme"]
            ps.vues["coffre"].coffre.coffre = faux_coffre()
            f.resize(l, h)
            f.show()
            f.demarrer_connexion()
            attendre(app, f.a_jour, 15)
            base = f"{theme}_{l}x{h}"

            def capt(nom):
                tourner(app, .4)
                f.grab().save(str(SORTIE / f"{base}_{nom}.png"))
                faites.append(f"{base}_{nom}.png")

            pt = f.pages["tailscale"]
            f.aller("tailscale", anime=False)
            attendre(app, lambda: pt.rep is not None, 15)
            capt("tailscale")
            f.aller("systeme", anime=False)
            ve = ps.vues["etat"]
            attendre(app, lambda: ve.rep is not None, 15)
            capt("systeme_etat")
            ps.montrer("latence")
            vl = ps.vues["latence"]
            attendre(app, lambda: vl.rep is not None, 15)
            tourner(app, .5)
            g = vl.cartes["orbit"].graphique
            g.survoler(g.width() * .62)
            capt("systeme_latence")
            g.quitter()
            ps.vues["latence"].periodes.choisir("168")
            attendre(app, lambda: vl.rep is not None and vl.rep.get("h") == 168, 15)
            capt("systeme_latence_7j")
            ps.vues["latence"].periodes.choisir("24")
            ps.montrer("applis")
            va = ps.vues["applis"]
            attendre(app, lambda: va.rep is not None, 15)
            capt("systeme_applis")
            ps.montrer("coffre")
            capt("systeme_coffre")
            if l in (960, 1366):
                cj = ps.vues["coffre"].jeton
                cj.voir()
                attendre(app, cj.affiche, 10)
                cj.t_compte.stop()
                capt("systeme_coffre_jeton_visible")   # FAUX jeton du banc
                cj.cacher()
                lc = next(iter(ps.vues["coffre"].coffre.liste.lignes.values()))
                lc.supprimer_1()
                capt("systeme_coffre_supprimer_confirmer")
                lc.annuler()
            f.arreter_connexion()
            f.acces.arreter()
            f.close()
            f.deleteLater()
            tourner(app, .3)
    print("\n".join(str(SORTIE / n) for n in faites))


if __name__ == "__main__":
    main()
