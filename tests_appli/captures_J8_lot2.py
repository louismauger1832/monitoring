"""Captures J8 lot 2 (page Admin) : vraie fenêtre contre le faux relais, terminal connecté au FAUX serveur ssh local
(faux_ssh.py, 127.0.0.1:2299x) et coffre avec un keyring FACTICE (valeurs factices masquées). Sombre et clair.
Usage : python captures_J8_lot2.py [DOSSIER]   (défaut : working/captures/J8/lot2)"""
import os
import socket
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais"), str(Path(__file__).resolve().parent)]
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import faux_relais  # noqa: E402
import faux_ssh  # noqa: E402
from app import admin, coffre as cf, config, terminal_ssh as ts  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402
import capture_calme  # noqa: E402,F401  J8 correcteur : grab() après la fin des fondus de texte
from test_admin import FauxKeyring  # noqa: E402


def att(s):
    fin = time.time() + s
    while time.time() < fin:
        QApplication.processEvents()
        time.sleep(0.004)


def jusqua(cond, s=8):
    fin = time.time() + s
    while time.time() < fin and not cond():
        QApplication.processEvents()
        time.sleep(0.01)
    return cond()


SORTIE = Path(sys.argv[1] if len(sys.argv) > 1 else ICI / "captures" / "J8" / "lot2")
SORTIE.mkdir(parents=True, exist_ok=True)
os.environ["MONITORING_DOSSIER"] = str(SORTIE / "_conf")
s = socket.socket()
s.bind(("127.0.0.1", 0))
port_relais = s.getsockname()[1]
s.close()
faux_relais.demarrer(port_relais, "ok", duree=0.9)
port_ssh, cle_hote, etat_ssh, arreter_ssh = faux_ssh.demarrer()
kr_ssh, kr_coffre = FauxKeyring(), FauxKeyring()
ts.keyring = None
cf.keyring = kr_coffre                               # keyring FACTICE pour le coffre
_Session = ts.SessionSSH
admin.ts.SessionSSH = lambda: _Session(hote="127.0.0.1", port=port_ssh, cles=[], kr=kr_ssh,
                                       chemin_hotes_=SORTIE / "_conf" / "hotes_essai")
app = creer_application(["capt"])
for th in ("sombre", "clair"):
    for f_ in (SORTIE / "_conf" / "hotes_essai",):
        if f_.exists():
            f_.rename(f_.with_suffix(f".{time.time_ns()}"))   # premier contact à chaque thème (rien supprimé)
    f = Fenetre(dict(config.DEFAUTS, relais=f"http://127.0.0.1:{port_relais}", jeton=faux_relais.JETON, theme=th))
    f.resize(1280, 800)
    f.show()
    att(2.5)
    f.aller("admin")
    att(1.2)
    pa = f.pages["admin"]
    ct = pa.c_terminal
    f.grab().save(str(SORTIE / f"{th}_1_terminal_pas_connecte.png"))
    QTest.mouseClick(ct.b_cnx, Qt.MouseButton.LeftButton)
    jusqua(lambda: ct.p_hote.isVisible())
    att(0.6)
    f.grab().save(str(SORTIE / f"{th}_2_premier_contact_empreinte.png"))
    QTest.mouseClick(ct.b_confiance, Qt.MouseButton.LeftButton)
    jusqua(lambda: ct.p_mdp.isVisible())
    ct.e_mdp.setText(faux_ssh.MDP_ESSAI)
    att(0.6)
    f.grab().save(str(SORTIE / f"{th}_3_mot_de_passe.png"))
    QTest.mouseClick(ct.b_mdp, Qt.MouseButton.LeftButton)
    jusqua(lambda: pa.session.connecte)
    term = ct.terminal
    for cmd in ("couleur", "beaucoup", "couleur", "taille"):
        QTest.keyClicks(term, cmd)
        QTest.keyClick(term, Qt.Key.Key_Return)
        att(0.4)
    QTest.keyClicks(term, "ls -la")
    att(0.8)
    f.grab().save(str(SORTIE / f"{th}_4_terminal_connecte.png"))
    f.resize(1000, 700)
    att(1.0)
    f.grab().save(str(SORTIE / f"{th}_5_terminal_connecte_1000x700.png"))
    f.resize(1280, 800)
    att(0.6)
    # coffre : valeurs factices masquées
    pa.segments.choisir(1)
    att(0.8)
    cc = pa.c_coffre
    for e in pa.coffre.entrees()[:3]:
        pa.coffre.definir_valeur(e["id"], "valeur-factice-" + e["id"])
    cc.e_nouveau.setText("Jeton Orbit (essai)")
    QTest.mouseClick(cc.b_ajouter, Qt.MouseButton.LeftButton)
    att(0.3)
    nouveau = next(e["id"] for e in pa.coffre.entrees() if e["libelle"] == "Jeton Orbit (essai)")
    cc.lignes[nouveau].champ.setText("valeur-factice-orbit")
    QTest.mouseClick(cc.lignes[nouveau].b_ok, Qt.MouseButton.LeftButton)
    for lj in cc.lignes.values():
        lj.rafraichir()
    att(0.8)
    f.grab().save(str(SORTIE / f"{th}_6_coffre_masque.png"))
    premier = pa.coffre.entrees()[0]["id"]
    QTest.mouseClick(cc.lignes[premier].b_copier, Qt.MouseButton.LeftButton)
    dernier = pa.coffre.entrees()[-1]["id"]
    QTest.mouseClick(cc.lignes[dernier].b_suppr, Qt.MouseButton.LeftButton)
    att(0.8)
    f.grab().save(str(SORTIE / f"{th}_7_coffre_copie_et_confirmation.png"))
    pa.segments.choisir(2)
    att(0.8)
    f.grab().save(str(SORTIE / f"{th}_8_tableau_des_agents.png"))
    pa.session.deconnecter()
    f.minuteur.stop()
    f.zone_notif.garder_a_la_fermeture = lambda: False
    f.close()
    att(0.3)
arreter_ssh()
print("captures dans", SORTIE)
