"""CPU au repos de l'appli (J16 lot A) : Fenetre contre le banc de charge (relais J16 + service + faux Shelly),
onglet Batterie (carte Charge lue toutes les 10 s) puis Vue (60 s), 60 s chacun ; temps processeur du processus.
    QT_QPA_PLATFORM=offscreen venv/bin/python tests_appli3/mesure_J16A.py
"""
import json, os, sys, tempfile, time
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring3_m16a_")
sys.dont_write_bytecode = True
ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI)]
from PySide6.QtWidgets import QApplication  # noqa: E402
from app3.fenetre import Fenetre  # noqa: E402
from banc_charge import BancCharge  # noqa: E402


def tourner(app, s):
    fin = time.monotonic() + s
    while time.monotonic() < fin:
        app.processEvents()
        time.sleep(0.01)


def main():
    banc = BancCharge(Path(tempfile.mkdtemp(prefix="m16a_")), lecture=1, toggle=900, renouvellement=300, duree_s=400)
    res = {}
    try:
        banc.lancer()
        app = QApplication.instance() or QApplication([])
        f = Fenetre({"relais": banc.url, "jeton": banc.jeton, "theme": "pale"})
        f.resize(1366, 768)
        f.show()
        f.demarrer_connexion()
        tourner(app, 8)
        s = f.pages["batterie"].suivi_charge
        for cle in ("batterie", "vue", "processus"):
            f.aller(cle, anime=False)
            tourner(app, 5)
            n, c0, t0 = s.nb_lectures, time.process_time(), time.monotonic()
            tourner(app, 60)
            dt = time.monotonic() - t0
            res[cle] = {"cpu_pct": round(100 * (time.process_time() - c0) / dt, 2), "lectures_charge_60s": s.nb_lectures - n}
        f.arreter_connexion()
        f.acces.arreter()
        s.arreter()
        f.close()
    finally:
        banc.arreter()
    print(json.dumps(res, ensure_ascii=False))
    (ICI / "mesure_J16A.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
