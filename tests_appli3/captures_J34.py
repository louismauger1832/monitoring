"""Captures de la 3.4 (onglet Claude : bouton d'action qui suit la sélection, confirmation de l'arrêt à côté du
bouton) dans l'appli RÉELLE (Fenetre), hors écran, pâle (clair) et vif (sombre), 1366×768 (page ≈ 1310 px) et
960×700 (page ≈ 904 px). Faux transport (tests_appli3/faux_j23.py, données FICTIVES, aucun réseau).

    QT_QPA_PLATFORM=offscreen timeout 10m venv/bin/python tests_appli3/captures_J34.py [avant|apres]
Sortie : working/captures/app3_J34/<avant|apres>/.
"""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring3_cap34_")
os.environ["MONITORING_COFFRE_ESSAI"] = "memoire"
sys.dont_write_bytecode = True
ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI), str(ICI.parent / "faux_relais"), str(ICI.parent / "tests_appli")]

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
import capture_calme  # noqa: E402,F401  avant tout grab()
import faux_j23 as FJ  # noqa: E402
from app3.fenetre import Fenetre  # noqa: E402
from app3.ui import theme as theme_ui  # noqa: E402

QUAND = sys.argv[1] if len(sys.argv) > 1 else "apres"
SORTIE = ICI.parent / "captures" / "app3_J34" / QUAND
TAILLES = ((1366, 768), (960, 700))
JETON = "jeton-de-TEST-captures-34"


def tourner(s):
    fin = time.monotonic() + s
    while time.monotonic() < fin:
        app.processEvents()
        time.sleep(0.01)


def attendre(cond, s):
    fin = time.monotonic() + s
    while time.monotonic() < fin and not cond():
        app.processEvents()
        time.sleep(0.02)
    return cond()


def main():
    SORTIE.mkdir(parents=True, exist_ok=True)
    faites = []
    for th, (l, h) in (("pale", (1366, 768)), ("vif", (960, 700))):
        theme_ui.appliquer(app, th)
        faux = FJ.FauxClaude()
        f = Fenetre({"relais": "http://127.0.0.1:9", "jeton": JETON, "theme": th})
        f.acces._faire = faux
        f.etat.connexion_changee("en_ligne", {})
        f.resize(l, h)
        f.show()
        base = f"{th}_{l}x{h}"

        def capt(nom, w=None):
            tourner(.5)
            chemin = SORTIE / f"{base}_{nom}.png"
            (w or f).grab().save(str(chemin))
            faites.append(str(chemin))

        f.aller("claude", anime=False)
        pc = f.pages["claude"]
        attendre(lambda: pc.rep is not None and pc.corbeille is not None, 10)
        pc.cocher(FJ.uuid(4))
        pc.cocher(FJ.uuid(5))
        capt("1_selection_arretees")
        pc.armer_suppression()
        capt("4_confirmer_suppression")
        pc.annuler_confirmation()
        pc.coches.clear()
        pc.cocher(FJ.uuid(1))
        pc.cocher(FJ.uuid(3))
        capt("2_selection_lancees")
        pc.armer_arret()
        capt("3_confirmer_arret")
        pc.annuler_confirmation()
        pc.cocher(FJ.uuid(4))
        capt("2b_selection_mixte")
        pc.coches.clear()
        pc._montrer_actions()
        m = pc.ouvrir_corbeille()
        tourner(.3)
        capt("5_corbeille", m)
        m.close()
        f.arreter_connexion()
        f.acces.arreter()
        f.close()
        f.deleteLater()
        tourner(.3)
    print("\n".join(faites))


if __name__ == "__main__":
    main()
