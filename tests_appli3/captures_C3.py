"""Captures du lot C3 (J6) : Système › État, Latence, Coffre, Tailscale, Réglages, Vue d'ensemble, à 960×600 et
1366×768, pâle et vif, dans la vraie fenêtre (Fenetre) avec le faux transport des tests (réponses au format du relais,
textes du relais avec « (s) »). C3_ANCIEN=<copie> : mêmes images avec l'ancien code (préfixe « avant_»).

    QT_QPA_PLATFORM=offscreen venv/bin/python tests_appli3/captures_C3.py
"""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring3_c3_")
os.environ["MONITORING_COFFRE_ESSAI"] = "memoire"
sys.dont_write_bytecode = True
ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI), str(ICI.parent / "tests_serveur")]
if os.environ.get("C3_ANCIEN"):
    sys.path.insert(0, os.environ["C3_ANCIEN"])

from PySide6.QtWidgets import QApplication  # noqa: E402

from app3.fenetre import Fenetre  # noqa: E402
from app3.ui import theme as theme_ui  # noqa: E402
import banc_v3  # noqa: E402
import test_tailscale_systeme as TS  # noqa: E402

SORTIE = ICI.parent / "captures" / "app3_C3"
PREFIXE = "avant_" if os.environ.get("C3_ANCIEN") else "apres_"


def tourner(app, s):
    fin = time.monotonic() + s
    while time.monotonic() < fin:
        app.processEvents()
        time.sleep(0.01)


def main():
    SORTIE.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    faites = []
    for th in ("pale", "vif"):
        theme_ui.appliquer(app, th)
        for (l, h) in ((960, 600), (1366, 768)):
            f = Fenetre({"relais": "http://127.0.0.1:8565", "jeton": "x" * 24, "theme": th})
            rel = TS.FauxRelais()
            sy = TS.rep_systeme()
            sy["securite"]["resume"]["texte"] = "23 connexion(s) réussie(s) (dont 23 Tailscale SSH), 3 refusée(s)"
            rel.systeme = sy
            f.acces._faire = rel
            f.resize(l, h)
            f.show()
            f.etat.recevoir("complet", banc_v3.Faux().etat())
            f.etat.connexion_changee("en_ligne", {})
            base = f"{PREFIXE}{th}_{l}x{h}"

            def capt(nom):
                tourner(app, .6)
                f.bandeau.hide()          # « mesures figées » : le faux état du banc est daté, sans intérêt ici
                tourner(app, .05)
                f.grab().save(str(SORTIE / f"{base}_{nom}.png"))
                faites.append(f"{base}_{nom}.png")
            f.aller("vue", anime=False)
            capt("vue")
            f.aller("systeme", anime=False)
            for v in ("etat", "latence", "coffre"):
                f.pages["systeme"].montrer(v)
                capt(f"systeme_{v}")
            f.aller("tailscale", anime=False)
            capt("tailscale")
            f.aller("reglages", anime=False)
            capt("reglages")
            f.aller("notes", anime=False)
            capt("notes")
            f.arreter_connexion()
            f.acces.arreter()
            f.close()
            f.deleteLater()
            tourner(app, .3)
    print("\n".join(str(SORTIE / n) for n in faites))


if __name__ == "__main__":
    main()
