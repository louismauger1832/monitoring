"""CPU de l'appli au repos sur les onglets Tailscale et Système (J4 lot A2) : Fenetre réelle 1366×768 hors écran,
connectée au relais d'essai (flux vivant compris), un onglet affiché, souris immobile. Mesure serveur indicative
(la mesure réelle sous Windows est au J6). Rien n'est touché : lectures seulement.

    A2_URL=http://127.0.0.1:8486 A2_JETON=<fichier du jeton de TEST> [A2_DUREE=60] \
      QT_QPA_PLATFORM=offscreen venv/bin/python tests_appli3/mesure_J4A2.py
"""
import json
import os
import resource
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring3_mes_")
os.environ["MONITORING_COFFRE_ESSAI"] = "memoire"     # jamais le Gestionnaire d'identification réel
sys.dont_write_bytecode = True
ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI)]

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app3.fenetre import Fenetre  # noqa: E402
from app3.ui import theme as theme_ui  # noqa: E402


def cpu_s():
    r = resource.getrusage(resource.RUSAGE_SELF)
    return r.ru_utime + r.ru_stime


def tourner(app, s):
    """La vraie boucle Qt (comme app.exec), arrêtée par un minuteur : aucune attente active du script."""
    boucle = QEventLoop()
    QTimer.singleShot(int(s * 1000), boucle.quit)
    boucle.exec()


def main():
    url = os.environ["A2_URL"]
    jeton = Path(os.environ["A2_JETON"]).read_text(encoding="utf-8").strip()
    duree = float(os.environ.get("A2_DUREE", "60"))
    app = QApplication.instance() or QApplication([])
    theme_ui.appliquer(app, "pale")
    f = Fenetre({"relais": url, "jeton": jeton, "theme": "pale"})
    f.resize(1366, 768)
    f.show()
    f.demarrer_connexion()
    fin = time.monotonic() + 15
    while time.monotonic() < fin and not f.a_jour():
        tourner(app, .05)
    res = {}
    for cle, vue in (("tailscale", None), ("systeme", "etat"), ("systeme", "latence"), ("systeme", "applis"),
                     ("systeme", "coffre")):
        f.aller(cle, anime=False)
        if vue:
            f.pages["systeme"].montrer(vue)
        tourner(app, 8)                       # premières lectures et rendus faits
        o0, c0, t0 = f.acces.octets, cpu_s(), time.monotonic()
        n0 = f.acces.nb_requetes
        tourner(app, duree)
        dt = time.monotonic() - t0
        nom = cle + (f"/{vue}" if vue else "")
        res[nom] = {"cpu_pct": round(100 * (cpu_s() - c0) / dt, 2), "duree_s": round(dt, 1),
                    "requetes": f.acces.nb_requetes - n0, "octets_ponctuels": f.acces.octets - o0}
        print(nom, res[nom], flush=True)
    f.arreter_connexion()
    f.acces.arreter()
    sortie = ICI / "mesure_J4A2.json"
    sortie.write_text(json.dumps({"date": time.strftime("%Y-%m-%d %H:%M"), "fenetre": "1366x768 pâle",
                                  "note": "processus entier (flux vivant 0,7 s compris), vraie boucle Qt", "mesures": res}, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    print(sortie)


if __name__ == "__main__":
    main()
