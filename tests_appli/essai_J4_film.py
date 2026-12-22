"""Essai J4 « filmé » : la vraie fenêtre (faux relais), images prises toutes les ~45 ms pendant un clic sur une tuile
(appui, onde, élément partagé), puis un retour par le menu, puis un changement de page ; planche finale + mesures
(nombre d'images par transition, durée jusqu'au repos)."""
import os, socket, sys, time
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais")]
from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtGui import QImage, QMouseEvent, QPainter, QColor, QFont
from PySide6.QtWidgets import QApplication
import faux_relais
from app import config
from app.fenetre import Fenetre, creer_application

SORTIE = Path(sys.argv[1] if len(sys.argv) > 1 else ICI / "captures" / "J4" / "film"); SORTIE.mkdir(parents=True, exist_ok=True)
os.environ["MONITORING_DOSSIER"] = str(SORTIE / "_conf")
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
faux_relais.demarrer(port, "ok", duree=0.9)
app = creer_application(["film"])
f = Fenetre(dict(config.DEFAUTS, relais=f"http://127.0.0.1:{port}", jeton=faux_relais.JETON, theme="sombre"))
f.resize(1280, 800); f.show()
def att(s):
    fin = time.time() + s
    while time.time() < fin: app.processEvents(); time.sleep(0.003)
att(3)
images = []
def filmer(nom, duree, pas=0.045):
    t0 = time.time(); n = 0
    while time.time() - t0 < duree:
        att(pas); img = f.grab().toImage(); images.append((f"{nom} +{int((time.time()-t0)*1000)} ms", img)); n += 1
    return n
def souris(w, typ, pos):
    QApplication.sendEvent(w, QMouseEvent(typ, pos, w.mapToGlobal(pos), Qt.MouseButton.LeftButton,
                           Qt.MouseButton.LeftButton if typ == QMouseEvent.Type.MouseButtonPress else Qt.MouseButton.NoButton,
                           Qt.KeyboardModifier.NoModifier))
t = f.pages["ensemble"].t_services
pos = QPointF(t.width() * .4, t.height() * .5)
souris(t, QMouseEvent.Type.MouseButtonPress, pos); n1 = filmer("appui", 0.18)
t0 = time.time(); souris(t, QMouseEvent.Type.MouseButtonRelease, pos); n2 = filmer("tuile→Services", 0.9)
tr = getattr(f, "_transition", None)
fin_tr = None
while time.time() - t0 < 3:
    att(0.01)
    try:
        if tr is None or not tr.isVisible(): fin_tr = time.time() - t0; break
    except RuntimeError: fin_tr = time.time() - t0; break
f.aller("ensemble"); n3 = filmer("menu→Vue d'ensemble", 0.7)
f.aller("tailscale"); n4 = filmer("menu→Tailscale", 0.7)
# planche : 4 images par ligne, 320 px de large
cles = [images[i] for i in range(0, len(images), max(1, len(images) // 24))][:24]
W, H = 320, 200
pl = QImage(W * 4, (H + 18) * ((len(cles) + 3) // 4), QImage.Format.Format_RGB32); pl.fill(QColor("#111"))
p = QPainter(pl); p.setFont(QFont("DejaVu Sans", 9)); p.setPen(QColor("#ddd"))
for i, (nom, img) in enumerate(cles):
    x, y = (i % 4) * W, (i // 4) * (H + 18)
    p.drawImage(QRect(x, y + 18, W, H), img); p.drawText(x + 4, y + 13, nom)
p.end(); pl.save(str(SORTIE / "planche_film.png"))
print(f"images : appui {n1}, tuile→page {n2}, retour {n3}, menu {n4} ; transition tuile finie en {fin_tr:.2f} s" if fin_tr else "transition non finie en 3 s")
print("planche :", SORTIE / "planche_film.png")
