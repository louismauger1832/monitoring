"""Sonde de test_corrections_C5 (processus à part : QT_SCALE_FACTOR se lit au lancement de Qt).

    QT_SCALE_FACTOR=1.25 QT_QPA_PLATFORM=offscreen venv/bin/python -B tests_appli3/sonde_C5_echelle.py 1093x614,960x600
Dernière ligne de sortie : JSON {"<thème>_<LxH>": [constats]} (liste vide = aucun chevauchement, rien d'écrasé).
"""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring3_c5e_")
os.environ["MONITORING_COFFRE_ESSAI"] = "memoire"
sys.dont_write_bytecode = True
ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI)]

from PySide6.QtWidgets import QApplication  # noqa: E402

import test_corrections_C5 as T  # noqa: E402


def main():
    app = QApplication.instance() or QApplication([])
    res = {}
    for nom_theme in ("pale", "vif"):
        for t in sys.argv[1].split(","):
            L, H = (int(x) for x in t.split("x"))
            f = T.fenetre(app, nom_theme, (L, H))
            try:
                p = f.pages["batterie"]
                c = p.apercu.carte_charge
                T.poser_charge(p.suivi_charge, T.charge())
                c.boutons["couper"].click()
                T.attendre(app, lambda: False, 0.3)
                res[f"{nom_theme}_{L}x{H}"] = T.constats_apercu(p) if c.confirmation else ["confirmation non ouverte"]
            finally:
                T.fermer(app, f)
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
