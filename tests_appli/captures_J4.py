"""Captures J4 (design interactif) : vraie fenêtre contre le faux relais ; images prises PENDANT les animations :
courbes vivantes après quelques mesures, chiffres qui roulent, onde + enfoncement d'une carte, transition avec élément
partagé (tuile → page) à mi-course, transition simple entre deux pages. Usage : python captures_J4.py [DOSSIER]"""
import os, socket, sys, time
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais")]
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication
import faux_relais
from app import config
from app.fenetre import Fenetre, creer_application

def att(s):
    fin = time.time() + s
    while time.time() < fin:
        QApplication.processEvents(); time.sleep(0.004)

SORTIE = Path(sys.argv[1] if len(sys.argv) > 1 else ICI / "captures" / "J4"); SORTIE.mkdir(parents=True, exist_ok=True)
os.environ["MONITORING_DOSSIER"] = str(SORTIE / "_conf")
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
srv = faux_relais.demarrer(port, "ok", duree=0.9)
app = creer_application(["capt"])
for th in ("sombre", "clair"):
    f = Fenetre(dict(config.DEFAUTS, relais=f"http://127.0.0.1:{port}", jeton=faux_relais.JETON, theme=th))
    f.resize(1280, 800); f.show(); att(3)
    pe = f.pages["ensemble"]
    import random
    for i in range(24):                       # 24 mesures simulées : les courbes se remplissent
        pe.k_cpu.ajouter(25 + 20 * random.random() + 10 * (i % 6 == 0)); pe.k_ram.ajouter(34 + 3 * random.random())
        pe.k_temp.ajouter(46 + 4 * random.random())
    att(1.2); f.grab().save(str(SORTIE / f"{th}_ensemble_courbes.png"))
    # chiffre qui roule à mi-course
    pe.t_services.valeur.setText("18/19"); att(0.06); pe.t_services.valeur.setText("19/19"); att(0.09)
    f.grab().save(str(SORTIE / f"{th}_chiffre_qui_roule.png"))
    # appui sur une tuile : onde + enfoncement (sans relâcher)
    t = pe.t_tailscale
    c = QPointF(t.width() * .35, t.height() * .45)
    QApplication.sendEvent(t, QMouseEvent(QMouseEvent.Type.MouseButtonPress, c, t.mapToGlobal(c), Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    att(0.16); f.grab().save(str(SORTIE / f"{th}_appui_onde.png"))
    QApplication.sendEvent(t, QMouseEvent(QMouseEvent.Type.MouseButtonRelease, c, t.mapToGlobal(c), Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
    att(0.20); f.grab().save(str(SORTIE / f"{th}_transition_element_partage_mi.png"))
    att(1.2); f.grab().save(str(SORTIE / f"{th}_transition_element_partage_fin.png"))
    f.aller("services"); att(0.12); f.grab().save(str(SORTIE / f"{th}_transition_simple_mi.png"))
    att(1.0); f.minuteur.stop(); f.close()
print("captures dans", SORTIE)
