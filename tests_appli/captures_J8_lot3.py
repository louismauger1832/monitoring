"""Captures J8 lot 3 (Paramètres + thèmes) : vraie fenêtre contre le faux relais.
- page Paramètres sombre + clair (haut et bas de la page), 1280×800 et 1000×700 ;
- planche de toutes les palettes : Vue d'ensemble en miniature, sombre et clair ;
- mode compact (sombre + clair, sur le fond de l'appli).
Usage : python captures_J8_lot3.py [DOSSIER]"""
import os, socket, sys, time
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais")]
from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
from PySide6.QtWidgets import QApplication
import faux_relais
from app import config, theme
from app.fenetre import Fenetre, creer_application
import capture_calme  # noqa: E402,F401  J8 correcteur : grab() après la fin des fondus de texte


def att(s):
    fin = time.time() + s
    while time.time() < fin:
        QApplication.processEvents(); time.sleep(0.004)


def attendre(cond, max_s=8):
    fin = time.time() + max_s
    while time.time() < fin and not cond():
        QApplication.processEvents(); time.sleep(0.01)


SORTIE = Path(sys.argv[1] if len(sys.argv) > 1 else ICI / "captures" / "J8" / "lot3"); SORTIE.mkdir(parents=True, exist_ok=True)
os.environ["MONITORING_DOSSIER"] = str(SORTIE / "_conf")
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
srv = faux_relais.demarrer(port, "ok", duree=0.9)
app = creer_application(["capt"])
seul = sys.argv[2] if len(sys.argv) > 2 else ""


def fenetre(th, palette="nuit", taille=(1280, 800)):
    f = Fenetre(dict(config.DEFAUTS, relais=f"http://127.0.0.1:{port}", jeton=faux_relais.JETON, theme=th,
                     palette=palette))
    f.resize(*taille); f.show()
    attendre(f.a_jour); att(0.6)
    return f


# 1. page Paramètres
if seul in ("", "page"):
    for th in ("sombre", "clair"):
        for taille in ((1280, 800), (1000, 700), (960, 640)):
            f = fenetre(th, taille=taille)
            f.aller("parametres"); att(1.4)
            pg = f.pages["parametres"]
            nom = f"{th}_parametres_{taille[0]}x{taille[1]}"
            f.grab().save(str(SORTIE / f"{nom}_haut.png"))
            barre = pg.verticalScrollBar()
            barre.setValue(barre.maximum() // 2); att(0.5); f.grab().save(str(SORTIE / f"{nom}_milieu.png"))
            barre.setValue(barre.maximum()); att(0.5); f.grab().save(str(SORTIE / f"{nom}_bas.png"))
            f.minuteur.stop(); f.zone_notif.quitter_vraiment = True; f.close(); f.deleteLater(); att(0.2)

# 2. planche : Vue d'ensemble de chaque palette, sombre et clair
if seul in ("", "planche"):
    W, H, M = 512, 320, 18
    pals = theme.ORDRE_PALETTES
    for th in ("sombre", "clair"):
        planche = QPixmap(M + len(pals[:4]) * (W + M), M + 2 * (H + 46))
        planche.fill(QColor("#20222a") if th == "sombre" else QColor("#d9dce4"))
        p = QPainter(planche); p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        f = fenetre(th, "nuit")
        for i, cle in enumerate(pals):
            f.conf["palette"] = cle
            f._appliquer_theme(animer=False); att(0.5)
            img = f.grab().scaled(W, H, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            x, y = M + (i % 4) * (W + M), M + (i // 4) * (H + 46)
            p.drawPixmap(x, y, img)
            fo = QFont(); fo.setPixelSize(17); fo.setBold(True); p.setFont(fo)
            p.setPen(QColor("#ffffff") if th == "sombre" else QColor("#141a33"))
            p.drawText(QRectF(x, y + H + 4, W, 30), Qt.AlignmentFlag.AlignLeft, f"{theme.nom_palette(cle)} · {th}")
            img.save(str(SORTIE / f"palette_{cle}_{th}.png"))
        p.end()
        planche.save(str(SORTIE / f"planche_palettes_{th}.png"))
        f.minuteur.stop(); f.zone_notif.quitter_vraiment = True; f.close(); f.deleteLater(); att(0.2)

# 3. mode compact (posé sur un morceau du fond de l'appli pour voir le verre)
if seul in ("", "compact"):
    for th, pal in (("sombre", "nuit"), ("clair", "nuit"), ("sombre", "lavande"), ("clair", "sauge")):
        f = fenetre(th, pal)
        from app.parametres import regler
        regler(f, "compact", True); att(0.8)
        c = f.pages["parametres"].options.compact
        c.maj(f.etat); att(0.8)
        fond = f.grab(f.rect().adjusted(300, 120, 0, 0)).copy(0, 0, c.width() + 80, c.height() + 60)
        p = QPainter(fond); p.drawPixmap(40, 30, c.grab()); p.end()
        fond.save(str(SORTIE / f"compact_{pal}_{th}.png"))
        regler(f, "compact", False)
        f.minuteur.stop(); f.zone_notif.quitter_vraiment = True; f.close(); f.deleteLater(); att(0.2)
    from PySide6.QtGui import QImage
    ims = [QImage(str(SORTIE / f"compact_{pal}_{th}.png")) for th, pal in
           (("sombre", "nuit"), ("clair", "nuit"), ("sombre", "lavande"), ("clair", "sauge"))]
    out = QImage(max(i.width() for i in ims), sum(i.height() + 10 for i in ims), QImage.Format.Format_ARGB32)
    out.fill(QColor("#808080")); p = QPainter(out); y = 0
    for i in ims:
        p.drawImage(0, y, i); y += i.height() + 10
    p.end(); out.save(str(SORTIE / "planche_compact.png"))
print("captures dans", SORTIE)
srv.shutdown()
