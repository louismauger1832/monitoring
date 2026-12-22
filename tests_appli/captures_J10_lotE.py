"""Captures J10 lot E (v0.9) : page Admin, segment « Actions » (actions rapides + programmation), confirmations,
résultat d'une action, programmation à 1000 × 700 ; en sombre et en clair, contre le faux relais (rien d'exécuté).
Usage : venv/bin/python tests_appli/captures_J10_lotE.py [DOSSIER]   (défaut : working/captures/J10/lotE)"""
import os
import socket
import sys
import time
from datetime import date, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais"), str(Path(__file__).resolve().parent)]
from PySide6.QtWidgets import QApplication  # noqa: E402
import faux_relais  # noqa: E402
import faux_actions_v09  # noqa: E402
from app import config  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402
import capture_calme  # noqa: E402,F401


def att(s, c=None):
    fin = time.time() + s
    while time.time() < fin:
        QApplication.processEvents()
        if c is not None and c():
            return True
        time.sleep(0.01)
    return c() if c else True


SORTIE = Path(sys.argv[1] if len(sys.argv) > 1 else ICI / "captures" / "J10" / "lotE")
SORTIE.mkdir(parents=True, exist_ok=True)
os.environ["MONITORING_DOSSIER"] = str(SORTIE / "_conf")
s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
srv = faux_relais.demarrer(port, "pastilles", duree=0.9)
app = creer_application(["capt"])
for th in ("sombre", "clair"):
    faux_actions_v09.exemples()
    f = Fenetre(dict(config.DEFAUTS, relais=f"http://127.0.0.1:{port}", jeton=faux_relais.JETON, theme=th))
    f.resize(1280, 900)
    f.show()
    att(6, f.a_jour)
    f.aller("admin")
    p = f.pages["admin"]
    p.segments.choisir(3)
    att(6, lambda: p.c_prog.donnees is not None)
    att(1.5)
    f.grab().save(str(SORTIE / f"{th}_admin_actions.png"))
    # confirmation « Tous les sites en vert » (variante pastilles : orange, violet, gris)
    p.c_rapides.lignes["sites_vert"].bouton.click()
    att(1.0)
    f.grab().save(str(SORTIE / f"{th}_confirmation_sites_vert.png"))
    f._confirmation_simple.b_ok.click()
    att(6, lambda: "Tous les sites en vert :" in p.c_rapides.l_msg.text())
    att(0.8)
    p.c_rapides.grab().save(str(SORTIE / f"{th}_carte_actions_resultat.png"))
    # programmation : confirmation d'un « Éteindre … une fois », puis la liste
    c = p.c_prog
    c.seg_site.choisir(1)
    c.seg_sens.choisir(1)
    c.seg_rep.choisir(0)
    c.e_heure.setText("22:15")
    c.e_date.setText((date.today() + timedelta(days=3)).strftime("%d/%m/%Y"))
    c.b_ajouter.click()
    att(1.0)
    f.grab().save(str(SORTIE / f"{th}_confirmation_programmer.png"))
    f._confirmation_simple.b_ok.click()
    att(6, lambda: c.donnees is not None and len(c.donnees["taches"]) == 5)
    att(1.0)
    p.verticalScrollBar().setValue(c.y() - 10)
    att(0.8)
    f.grab().save(str(SORTIE / f"{th}_admin_programmation.png"))
    c.grab().save(str(SORTIE / f"{th}_carte_programmation.png"))
    # petite fenêtre (PC du lycée)
    f.resize(1000, 700)
    att(1.5)
    p.verticalScrollBar().setValue(0)
    att(0.8)
    f.grab().save(str(SORTIE / f"{th}_admin_actions_1000x700.png"))
    p.verticalScrollBar().setValue(c.y() - 10)
    att(0.8)
    f.grab().save(str(SORTIE / f"{th}_programmation_1000x700.png"))
    f.close()
    f.deleteLater()
    att(0.5)
srv.shutdown()
print("captures dans", SORTIE)
